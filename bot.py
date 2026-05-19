import requests
import json
import sys
import os
from pathlib import Path
import PyPDF2
from langchain.text_splitter import RecursiveCharacterTextSplitter

# Try to import additional libraries for DOCX and image support
try:
    from docx import Document
    DOCX_SUPPORT = True
except ImportError:
    DOCX_SUPPORT = False
    print("⚠️ python-docx not installed. DOCX files will not be supported.")
    print("   Install with: pip install python-docx")

try:
    from PIL import Image
    import pytesseract
    IMAGE_SUPPORT = True
except ImportError:
    IMAGE_SUPPORT = False
    print("⚠️ PIL/pytesseract not installed. Image files will not be supported.")
    print("   Install with: pip install Pillow pytesseract")

class OpenRouterChatBot:
    def __init__(self, api_key):
        self.api_key = api_key
        self.api_url = "https://openrouter.ai/api/v1/chat/completions"
        self.conversation_history = [
            {"role": "system", "content": "You are a helpful assistant that can analyze documents and provide summaries."}
        ]
        
    def extract_text_from_pdf(self, pdf_path):
        """Extract text from PDF file"""
        try:
            text = ""
            with open(pdf_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                num_pages = len(pdf_reader.pages)
                
                print(f"📄 Processing PDF with {num_pages} pages...")
                
                for page_num in range(num_pages):
                    page = pdf_reader.pages[page_num]
                    text += page.extract_text()
                    
            return text
        except Exception as e:
            print(f"❌ Error extracting PDF text: {e}")
            return None
    
    def extract_text_from_txt(self, txt_path):
        """Extract text from TXT file"""
        try:
            with open(txt_path, 'r', encoding='utf-8') as file:
                text = file.read()
            print(f"📄 Processing TXT file with {len(text)} characters...")
            return text
        except Exception as e:
            print(f"❌ Error extracting TXT text: {e}")
            return None
    
    def extract_text_from_docx(self, docx_path):
        """Extract text from DOCX file"""
        if not DOCX_SUPPORT:
            return "❌ python-docx not installed. Please install with: pip install python-docx"
        
        try:
            doc = Document(docx_path)
            text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
            print(f"📄 Processing DOCX file with {len(text)} characters...")
            return text
        except Exception as e:
            print(f"❌ Error extracting DOCX text: {e}")
            return None
    
    def extract_text_from_image(self, image_path):
        """Extract text from image using OCR with automatic Tesseract path detection"""
        if not IMAGE_SUPPORT:
            return "❌ PIL/pytesseract not installed. Please install with: pip install Pillow pytesseract"
        
        try:
            import pytesseract
            from PIL import Image
            
            # Common Tesseract installation paths on Windows
            tesseract_paths = [
                r'C:\Program Files\Tesseract-OCR\tesseract.exe',
                r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe',
                r'C:\Users\{}\AppData\Local\Programs\Tesseract-OCR\tesseract.exe'.format(os.getenv('USERNAME')),
            ]
            
            # Also check if tesseract is in PATH
            import shutil
            tesseract_in_path = shutil.which('tesseract')
            
            if tesseract_in_path:
                pytesseract.pytesseract.tesseract_cmd = tesseract_in_path
            else:
                for path in tesseract_paths:
                    if os.path.exists(path):
                        pytesseract.pytesseract.tesseract_cmd = path
                        break
                else:
                    return "❌ Tesseract OCR not found.\n\n" \
                           "Please install Tesseract from:\n" \
                           "https://github.com/UB-Mannheim/tesseract/wiki\n\n" \
                           "After installation, restart your terminal.\n\n" \
                           "Alternative: Use PDF files instead of images."
            
            # Open and process image
            image = Image.open(image_path)
            
            # Resize large images for better performance
            max_size = 2000
            if max(image.size) > max_size:
                ratio = max_size / max(image.size)
                new_size = (int(image.size[0] * ratio), int(image.size[1] * ratio))
                image = image.resize(new_size, Image.Resampling.LANCZOS)
                print(f"🖼️ Resized image to {new_size}")
            
            print(f"🖼️ Processing image: {os.path.basename(image_path)}")
            
            # Perform OCR with English language
            text = pytesseract.image_to_string(image, lang='eng')
            
            if not text or len(text.strip()) == 0:
                return "❌ No text could be detected in the image.\n\n" \
                       "Possible reasons:\n" \
                       "• Image is blurry or low quality\n" \
                       "• Image contains no readable text\n" \
                       "• Try converting to PDF and uploading that instead"
            
            print(f"✅ Extracted {len(text)} characters from image")
            return text
            
        except Exception as e:
            return f"❌ Error: {str(e)}\n\nPlease ensure Tesseract is properly installed."

    def chunk_text(self, text, chunk_size=2000, chunk_overlap=200):
        """Split text into manageable chunks"""
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", " ", ""]
        )
        chunks = text_splitter.split_text(text)
        return chunks
    
    def summarize_text(self, text, model="deepseek/deepseek-chat"):
        """Generate summary of text using AI"""
        # Create a prompt for summarization
        prompt = f"""Please provide a comprehensive summary of the following text. Include key points, main ideas, and important details.

Text to summarize:
{text[:3000]}

Summary:"""
        
        # Temporarily save current history
        temp_history = self.conversation_history.copy()
        
        # Create a new conversation for summarization
        self.conversation_history = [
            {"role": "system", "content": "You are a document summarization expert. Provide clear, concise summaries."},
            {"role": "user", "content": prompt}
        ]
        
        # Get summary
        summary = self.send_message(prompt, model)
        
        # Restore original history
        self.conversation_history = temp_history
        
        return summary
    
    def process_file_and_summarize(self, file_path, model="deepseek/deepseek-chat"):
        """Process and summarize various file types"""
        
        # Check if file exists
        if not os.path.exists(file_path):
            return f"❌ File not found: {file_path}"
        
        file_ext = os.path.splitext(file_path)[1].lower()
        
        print(f"\n📖 Reading file: {file_path}")
        
        # Extract text based on file type
        if file_ext == '.pdf':
            full_text = self.extract_text_from_pdf(file_path)
        elif file_ext == '.txt':
            full_text = self.extract_text_from_txt(file_path)
        elif file_ext == '.docx':
            full_text = self.extract_text_from_docx(file_path)
        elif file_ext in ['.png', '.jpg', '.jpeg']:
            full_text = self.extract_text_from_image(file_path)
        else:
            return f"❌ Unsupported file type: {file_ext}. Supported: .pdf, .txt, .docx, .png, .jpg, .jpeg"
        
        if not full_text or len(full_text.strip()) == 0:
            return "❌ No text could be extracted from the file. It might be empty, scanned, or corrupted."
        
        print(f"✅ Extracted {len(full_text)} characters")
        
        # If text is very long, summarize in chunks
        if len(full_text) > 5000:
            print("📝 Text is long, splitting into chunks for better processing...")
            chunks = self.chunk_text(full_text)
            print(f"📑 Split into {len(chunks)} chunks")
            
            # Summarize each chunk
            chunk_summaries = []
            for i, chunk in enumerate(chunks, 1):
                print(f"🔄 Processing chunk {i}/{len(chunks)}...")
                chunk_summary = self.summarize_text(chunk, model)
                chunk_summaries.append(chunk_summary)
            
            # Combine chunk summaries
            combined_summary = "\n\n".join(chunk_summaries)
            
            # Final summary of summaries
            print("📊 Creating final summary...")
            final_prompt = f"""Based on these section summaries, create a cohesive overall summary of the entire document:

{combined_summary}

Overall Document Summary:"""
            
            # Get final summary
            temp_history = self.conversation_history.copy()
            self.conversation_history = [
                {"role": "system", "content": "You are a document summarization expert."},
                {"role": "user", "content": final_prompt}
            ]
            
            final_summary = self.send_message(final_prompt, model)
            
            # Restore history
            self.conversation_history = temp_history
            
            return final_summary
        else:
            # Direct summarization for shorter texts
            return self.summarize_text(full_text, model)
    
    def process_multiple_files(self, file_paths, model="deepseek/deepseek-chat"):
        """Process and summarize multiple files"""
        all_summaries = []
        
        for file_path in file_paths:
            print(f"\n{'='*50}")
            print(f"Processing: {os.path.basename(file_path)}")
            print('='*50)
            
            summary = self.process_file_and_summarize(file_path, model)
            all_summaries.append({
                'file': os.path.basename(file_path),
                'summary': summary
            })
            
        return all_summaries
    
    def send_message_streaming(self, user_message, model="deepseek/deepseek-chat"):
        """Send a message and stream the response"""
        # Check if message contains file upload command
        if user_message.startswith('/upload'):
            return self.handle_file_upload(user_message, model)
        
        # Add user message to history
        self.conversation_history.append({"role": "user", "content": user_message})
        
        # Prepare headers
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Prepare payload
        payload = {
            "model": model,
            "messages": self.conversation_history,
            "stream": True,
            "temperature": 0.7,
            "max_tokens": 1000
        }
        
        try:
            # Make streaming request
            response = requests.post(self.api_url, headers=headers, json=payload, stream=True)
            response.raise_for_status()
            
            full_response = ""
            reasoning_tokens = 0
            
            # Process the stream
            for line in response.iter_lines():
                if line:
                    line = line.decode('utf-8')
                    if line.startswith('data: '):
                        data = line[6:]
                        
                        if data == '[DONE]':
                            break
                        
                        try:
                            chunk = json.loads(data)
                            
                            if 'choices' in chunk and len(chunk['choices']) > 0:
                                delta = chunk['choices'][0].get('delta', {})
                                content = delta.get('content', '')
                                if content:
                                    full_response += content
                                    print(content, end='', flush=True)
                            
                            if 'usage' in chunk:
                                reasoning_tokens = chunk['usage'].get('reasoning_tokens', 0)
                                
                        except json.JSONDecodeError:
                            continue
            
            print()
            if reasoning_tokens > 0:
                print(f"\n🔍 Reasoning tokens: {reasoning_tokens}")
            
            self.conversation_history.append({"role": "assistant", "content": full_response})
            return full_response
            
        except requests.exceptions.RequestException as e:
            error_msg = f"Error: {e}"
            print(error_msg)
            return error_msg
    
    def handle_file_upload(self, command, model):
        """Handle file upload commands - supports PDF, DOCX, TXT, and images"""
        parts = command.split()
        if len(parts) < 2:
            print("\n❌ Usage: /upload <file_path> [another_file_path ...]")
            return "Please specify file path(s) to upload. Example: /upload document.pdf"
        
        file_paths = parts[1:]
        
        # Supported file extensions
        supported_files = []
        unsupported_files = []
        
        for file_path in file_paths:
            # Check if file exists with original name
            if os.path.exists(file_path):
                ext = os.path.splitext(file_path)[1].lower()
                if ext in ['.pdf', '.docx', '.txt', '.png', '.jpg', '.jpeg']:
                    supported_files.append(file_path)
                else:
                    unsupported_files.append(file_path)
            else:
                # Try adding .pdf extension
                pdf_path = file_path if file_path.endswith('.pdf') else file_path + '.pdf'
                if os.path.exists(pdf_path):
                    supported_files.append(pdf_path)
                    print(f"📄 Found PDF file: {pdf_path}")
                else:
                    # Try adding .txt extension
                    txt_path = file_path if file_path.endswith('.txt') else file_path + '.txt'
                    if os.path.exists(txt_path):
                        supported_files.append(txt_path)
                        print(f"📄 Found TXT file: {txt_path}")
                    else:
                        unsupported_files.append(file_path)
        
        if unsupported_files:
            print(f"\n⚠️ Unsupported or not found: {', '.join(unsupported_files)}")
            print("Supported formats: PDF, DOCX, TXT, PNG, JPG, JPEG")
        
        if not supported_files:
            return "No supported files found. Please provide PDF, DOCX, TXT, or image files."
        
        # Process the supported files
        print(f"\n📁 Processing {len(supported_files)} file(s)...")
        
        if len(supported_files) == 1:
            summary = self.process_file_and_summarize(supported_files[0], model)
            print("\n" + "="*60)
            print("📝 SUMMARY:")
            print("="*60)
            print(summary)
            print("="*60)
            return summary
        else:
            summaries = self.process_multiple_files(supported_files, model)
            
            # Display summaries
            result = "\n\n" + "="*60 + "\n"
            result += "📚 MULTI-DOCUMENT SUMMARY REPORT\n"
            result += "="*60 + "\n\n"
            
            for item in summaries:
                result += f"📄 FILE: {item['file']}\n"
                result += "-"*40 + "\n"
                result += item['summary']
                result += "\n\n" + "-"*40 + "\n\n"
            
            print(result)
            return result
    
    def send_message(self, user_message, model="deepseek/deepseek-chat"):
        """Send a message without streaming"""
        # Check if message contains file upload command
        if user_message.startswith('/upload'):
            return self.handle_file_upload(user_message, model)
        
        # Add user message to history
        self.conversation_history.append({"role": "user", "content": user_message})
        
        # Prepare headers
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Prepare payload
        payload = {
            "model": model,
            "messages": self.conversation_history,
            "stream": False,
            "temperature": 0.7,
            "max_tokens": 1000
        }
        
        try:
            response = requests.post(self.api_url, headers=headers, json=payload)
            response.raise_for_status()
            
            result = response.json()
            assistant_message = result['choices'][0]['message']['content']
            
            if 'usage' in result and 'reasoning_tokens' in result['usage']:
                reasoning_tokens = result['usage']['reasoning_tokens']
                print(f"\n🔍 Reasoning tokens: {reasoning_tokens}")
            
            self.conversation_history.append({"role": "assistant", "content": assistant_message})
            
            return assistant_message
            
        except requests.exceptions.RequestException as e:
            error_msg = f"Error: {e}"
            print(error_msg)
            return error_msg
    
    def clear_history(self):
        """Clear conversation history"""
        self.conversation_history = [
            {"role": "system", "content": "You are a helpful assistant that can analyze documents and provide summaries."}
        ]
        print("✅ Conversation history cleared!")
    
    def get_history(self):
        """Get the full conversation history"""
        return self.conversation_history


def main():
    # Your OpenRouter API key
    API_KEY = os.getenv("OPENROUTER_API_KEY")
    
    # Create chatbot instance
    chatbot = OpenRouterChatBot(API_KEY)
    
    # Available models
    models = {
        '1': 'deepseek/deepseek-chat',
        '2': 'deepseek/deepseek-v4-flash',
        '3': 'openai/gpt-3.5-turbo',
        '4': 'meta-llama/llama-3.2-3b-instruct:free'
    }
    
    print("🤖 OpenRouter ChatBot with Multi-Format File Support!")
    print("=" * 60)
    
    # Show supported file types
    print("\n📁 Supported File Types:")
    print("  • PDF files (.pdf)")
    print("  • Word documents (.docx)")
    print("  • Text files (.txt)")
    print("  • Images (.png, .jpg, .jpeg) - with OCR")
    print("=" * 60)
    
    # Model selection
    print("\nAvailable models:")
    for key, model in models.items():
        print(f"{key}. {model}")
    
    model_choice = input("\nSelect model (default 1): ").strip() or '1'
    selected_model = models.get(model_choice, models['1'])
    print(f"\n✅ Using model: {selected_model}")
    
    # Streaming preference
    stream_choice = input("\nEnable streaming? (y/n, default y): ").strip().lower()
    use_streaming = stream_choice != 'n'
    
    print("\n" + "=" * 60)
    print("Commands:")
    print("  'quit' - Exit the chatbot")
    print("  'clear' - Clear conversation history")
    print("  'history' - Show conversation history")
    print("  'model' - Change model")
    print("  '/upload <file>' - Upload and summarize a file")
    print("  '/upload file1 file2' - Upload and summarize multiple files")
    print("=" * 60 + "\n")
    
    print("💡 Examples:")
    print("  /upload report.pdf")
    print("  /upload document.docx")
    print("  /upload image.png")
    print("  /upload file1.pdf file2.docx file3.txt")
    print("💡 Tip: You can type just the filename without .pdf extension")
    print("💡 Tip: Place your files in the same folder as this script or use full paths\n")
    
    while True:
        # Get user input
        user_input = input("You: ").strip()
        
        # Check for exit command
        if user_input.lower() == 'quit':
            print("\n👋 Goodbye!")
            break
        
        # Check for clear history command
        elif user_input.lower() == 'clear':
            chatbot.clear_history()
            continue
        
        # Check for show history command
        elif user_input.lower() == 'history':
            history = chatbot.get_history()
            print("\n📜 Conversation History:")
            print("-" * 50)
            for msg in history:
                if msg['role'] != 'system':
                    print(f"{msg['role'].upper()}: {msg['content'][:150]}...")
            print("-" * 50 + "\n")
            continue
        
        # Check for change model command
        elif user_input.lower() == 'model':
            print("\nAvailable models:")
            for key, model in models.items():
                print(f"{key}. {model}")
            new_choice = input("Select model: ").strip()
            if new_choice in models:
                selected_model = models[new_choice]
                print(f"✅ Model changed to: {selected_model}\n")
            else:
                print(f"⚠️ Invalid choice. Keeping current model: {selected_model}\n")
            continue
        
        # Skip empty messages
        if not user_input:
            continue
        
        # Get chatbot response
        if not user_input.startswith('/upload'):
            print("Bot: ", end="", flush=True)
        
        if use_streaming:
            response = chatbot.send_message_streaming(user_input, selected_model)
        else:
            response = chatbot.send_message(user_input, selected_model)
            if not user_input.startswith('/upload'):
                print(response)
        
        print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
        sys.exit(0)