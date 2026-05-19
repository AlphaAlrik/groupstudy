import os
import sys
from pathlib import Path
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import json
import httpx

# Add the current directory to path for imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from bot import OpenRouterChatBot
from config import settings


class AIService:
    _instance = None
    _bot = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._bot is None:
            # Use environment variable for API key
            api_key = os.getenv("OPENROUTER_API_KEY", "")
            self._bot = OpenRouterChatBot(api_key)
            # Use a good default model
            self.default_model = "deepseek/deepseek-v4-flash"
    
    @property
    def bot(self):
        return self._bot
    
    async def get_tagged_response(self, message: str, group_context: str = "", user_context: str = "") -> str:
        """Get AI response for @ai mentions with context"""
        try:
            # Build a context-rich prompt
            prompt = f"""You are Alpha, an AI study assistant in a group chat.
{group_context}
{user_context}

The user is asking for your help. Provide a helpful, concise, and friendly response.
Keep it educational and to the point (2-3 sentences maximum).

User: {message}

Alpha:"""
            
            # Use the bot's send_message method (synchronous)
            # Run it in a thread pool to avoid blocking
            import asyncio
            response = await asyncio.to_thread(
                self._bot.send_message, 
                prompt, 
                self.default_model
            )
            
            return response.strip()
            
        except Exception as e:
            print(f"❌ Error in get_tagged_response: {e}")
            return "Sorry, I'm having trouble right now. Please try again later."
    
    async def chat(self, message: str, context: Optional[str] = None, history: Optional[List[Dict]] = None) -> Dict[str, Any]:
        """Chat with AI with context awareness"""
        
        # Build prompt with context
        prompt = message
        if context:
            prompt = f"""Context: {context}

User Question: {message}

Please provide a helpful response as a study assistant."""

        # Create a temporary bot for this conversation if history is provided
        if history:
            temp_bot = OpenRouterChatBot(os.getenv("OPENROUTER_API_KEY"))
            temp_bot.conversation_history = [
                {"role": "system", "content": "You are a helpful study assistant for university students. You help with study groups, assignments, and academic questions."}
            ]
            # Add history
            for h in history[-5:]:  # Last 5 messages for context
                temp_bot.conversation_history.append(h)
            temp_bot.conversation_history.append({"role": "user", "content": prompt})
            
            import asyncio
            response = await asyncio.to_thread(temp_bot.send_message, prompt, self.default_model)
            return {
                "response": response,
                "conversation_id": None,
                "model_used": self.default_model
            }
        else:
            # Use main bot
            import asyncio
            response = await asyncio.to_thread(self._bot.send_message, prompt, self.default_model)
            return {
                "response": response,
                "conversation_id": None,
                "model_used": self.default_model
            }
    
    async def analyze_group_insights(self, group_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate AI-powered insights for a group"""
        
        prompt = f"""As an AI study group analyst, analyze this study group data and provide insights:

GROUP STATISTICS:
- Group Name: {group_data.get('name', 'Unknown')}
- Member Count: {group_data.get('member_count', 0)}
- Total Messages: {group_data.get('total_messages', 0)}
- Total Tasks: {group_data.get('total_tasks', 0)}
- Completed Tasks: {group_data.get('completed_tasks', 0)}
- Total Events: {group_data.get('total_events', 0)}
- Engagement Score: {group_data.get('engagement_score', 0)}/100

ACTIVITY PATTERNS:
- Most Active Day: {group_data.get('most_active_day', 'Unknown')}
- Activity Trend: {group_data.get('activity_trend', 'stable')}

TOP CONTRIBUTORS: {', '.join(group_data.get('top_contributors', []))}

Please provide:
1. A brief summary of group activity (1-2 sentences)
2. 3 specific, actionable recommendations to improve group engagement
3. What's working well in this group
4. Areas that need attention

Keep the response concise and practical."""

        import asyncio
        response = await asyncio.to_thread(self._bot.send_message, prompt, self.default_model)
        
        # Parse the AI response into structured insights
        lines = response.split('\n')
        
        summary = "Analysis of group activity based on available data."
        recommendations = []
        strengths = []
        weaknesses = []
        
        current_section = None
        for line in lines:
            line_lower = line.lower().strip()
            if 'summary' in line_lower or 'overview' in line_lower:
                current_section = 'summary'
            elif 'recommend' in line_lower or 'suggestion' in line_lower:
                current_section = 'recommendations'
            elif 'working well' in line_lower or 'strength' in line_lower:
                current_section = 'strengths'
            elif 'attention' in line_lower or 'improve' in line_lower or 'weakness' in line_lower:
                current_section = 'weaknesses'
            elif line and not line.startswith('-') and current_section:
                if current_section == 'summary' and len(line) > 10:
                    summary = line
                elif current_section == 'recommendations' and line.startswith('-'):
                    recommendations.append(line[1:].strip())
                elif current_section == 'strengths' and line.startswith('-'):
                    strengths.append(line[1:].strip())
                elif current_section == 'weaknesses' and line.startswith('-'):
                    weaknesses.append(line[1:].strip())
        
        if not recommendations:
            recommendations = [
                "Increase communication by posting regular updates",
                "Set clear deadlines for tasks and assignments",
                "Encourage members to share study resources"
            ]
        
        if not strengths:
            strengths = [f"The group has {group_data.get('member_count', 0)} members actively participating"]
        
        if not weaknesses and group_data.get('total_messages', 0) < 50:
            weaknesses = ["Low message volume - consider starting more discussions"]
        
        insights = []
        
        insights.append({
            "type": "ai_analysis",
            "icon": "psychology",
            "title": "AI Analysis",
            "message": summary
        })
        
        for strength in strengths[:2]:
            insights.append({
                "type": "positive",
                "icon": "trending_up",
                "title": "Strength",
                "message": strength
            })
        
        for rec in recommendations[:3]:
            insights.append({
                "type": "recommendation",
                "icon": "lightbulb",
                "title": "AI Recommendation",
                "message": rec
            })
        
        for weakness in weaknesses[:2]:
            insights.append({
                "type": "warning",
                "icon": "warning",
                "title": "Area for Improvement",
                "message": weakness
            })
        
        return {
            "summary": summary,
            "recommendations": recommendations,
            "strengths": strengths,
            "areas_for_improvement": weaknesses,
            "insights": insights
        }
    
    async def analyze_personal_insights(self, user_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate AI-powered personal insights for a user"""
        
        prompt = f"""As a personal study coach, analyze this student's activity and provide personalized insights:

STUDENT STATISTICS:
- Groups Joined: {user_data.get('group_count', 0)}
- Messages Sent: {user_data.get('message_count', 0)}
- Total Tasks: {user_data.get('total_tasks', 0)}
- Completed Tasks: {user_data.get('completed_tasks', 0)}
- Engagement Score: {user_data.get('engagement_score', 0)}/100
- Most Active Day: {user_data.get('most_active_day', 'Unknown')}

Please provide:
1. A personalized assessment of their study habits (2-3 sentences)
2. 2 specific recommendations to improve their learning effectiveness
3. A motivational message based on their activity level
4. Suggested study strategies based on their activity patterns

Keep the tone encouraging and practical."""

        import asyncio
        response = await asyncio.to_thread(self._bot.send_message, prompt, self.default_model)
        
        lines = response.split('\n')
        
        assessment = "Based on your activity patterns, here's your personalized analysis."
        recommendations = []
        motivational_message = "Keep up the great work!"
        study_strategies = []
        
        current_section = None
        for line in lines:
            line_lower = line.lower().strip()
            if 'assessment' in line_lower or 'habit' in line_lower:
                current_section = 'assessment'
            elif 'recommend' in line_lower or 'suggestion' in line_lower:
                current_section = 'recommendations'
            elif 'motivational' in line_lower or 'encourag' in line_lower:
                current_section = 'motivation'
            elif 'strategy' in line_lower:
                current_section = 'strategies'
            elif line and not line.startswith('-') and current_section:
                if current_section == 'assessment' and len(line) > 10:
                    assessment = line
                elif current_section == 'recommendations' and line.startswith('-'):
                    recommendations.append(line[1:].strip())
                elif current_section == 'motivation' and len(line) > 5:
                    motivational_message = line
                elif current_section == 'strategies' and line.startswith('-'):
                    study_strategies.append(line[1:].strip())
        
        if not recommendations:
            if user_data.get('message_count', 0) < 10:
                recommendations.append("Increase your participation in group discussions")
            if user_data.get('completed_tasks', 0) < user_data.get('total_tasks', 0):
                recommendations.append("Focus on completing pending tasks before deadlines")
            if user_data.get('group_count', 0) == 0:
                recommendations.append("Join study groups to collaborate with peers")
        
        insights = []
        
        insights.append({
            "type": "ai_coach",
            "icon": "school",
            "title": "Personal Study Coach",
            "message": assessment
        })
        
        for rec in recommendations[:3]:
            insights.append({
                "type": "recommendation",
                "icon": "emoji_objects",
                "title": "Personalized Tip",
                "message": rec
            })
        
        insights.append({
            "type": "motivation",
            "icon": "favorite",
            "title": "Motivation",
            "message": motivational_message
        })
        
        for strategy in study_strategies[:2]:
            insights.append({
                "type": "strategy",
                "icon": "schedule",
                "title": "Study Strategy",
                "message": strategy
            })
        
        return {
            "assessment": assessment,
            "recommendations": recommendations,
            "motivational_message": motivational_message,
            "study_strategies": study_strategies,
            "insights": insights
        }
    
    async def get_personalized_recommendations(self, context: str, user_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Generate personalized recommendations based on user context"""
        
        prompt = f"""As a study recommendation system, provide personalized recommendations for this student.

Context requested: {context}

Student profile:
- Academic level: {user_data.get('level', 'University')}
- Program: {user_data.get('program', 'General')}
- Groups: {user_data.get('group_count', 0)} groups
- Activity level: {user_data.get('engagement_score', 50)}/100

Generate 3 specific, actionable recommendations for {context} context.
Format each as: Title|Description|Priority(high/medium/low)

Example: "Join Study Groups|Connect with peers in your program|high"

Provide only the recommendations in this format, one per line."""

        import asyncio
        response = await asyncio.to_thread(self._bot.send_message, prompt, self.default_model)
        
        recommendations = []
        for line in response.strip().split('\n'):
            if '|' in line:
                parts = line.split('|')
                if len(parts) >= 2:
                    recommendations.append({
                        "type": context,
                        "title": parts[0].strip(),
                        "description": parts[1].strip(),
                        "priority": parts[2].strip() if len(parts) > 2 else "medium",
                        "icon": self._get_icon_for_context(context)
                    })
        
        default_recommendations = {
            "study_time": [
                {"title": "Optimal Study Time", "description": "Based on your activity, mornings work best for focused study", "priority": "high"},
                {"title": "Break Reminder", "description": "Use Pomodoro technique: 25min study, 5min break", "priority": "medium"},
                {"title": "Weekly Review", "description": "Set aside 30 minutes every Sunday to plan your week", "priority": "medium"}
            ],
            "group_match": [
                {"title": "Join Active Groups", "description": "Groups with regular discussions show better learning outcomes", "priority": "high"},
                {"title": "Collaborate on Tasks", "description": "Work with group members on assignments to deepen understanding", "priority": "medium"},
                {"title": "Share Resources", "description": "Contributing study materials builds stronger group bonds", "priority": "low"}
            ],
            "resource": [
                {"title": "Explore Shared Documents", "description": "Check the documents section for study materials", "priority": "high"},
                {"title": "Create Study Guides", "description": "Summarize key concepts and share with your group", "priority": "medium"},
                {"title": "Use External Resources", "description": "Khan Academy and Coursera offer free course materials", "priority": "low"}
            ]
        }
        
        if len(recommendations) < 3:
            defaults = default_recommendations.get(context, default_recommendations.get("study_time", []))
            for i, default in enumerate(defaults):
                if len(recommendations) < 3:
                    recommendations.append({
                        "type": context,
                        "title": default["title"],
                        "description": default["description"],
                        "priority": default["priority"],
                        "icon": self._get_icon_for_context(context)
                    })
        
        return recommendations[:5]
    
    async def get_overall_insights_analysis(self, overall_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate AI analysis of overall user progress across all groups"""
        
        prompt = f"""As an academic success analyst, provide an overview of this student's study journey:

OVERALL STATISTICS:
- Total Groups: {overall_data.get('total_groups', 0)}
- Total Messages: {overall_data.get('total_messages', 0)}
- Total Tasks: {overall_data.get('total_tasks', 0)}
- Completed Tasks: {overall_data.get('completed_tasks', 0)}
- Engagement Rate: {overall_data.get('engagement_rate', 0)}%
- Collaboration Score: {overall_data.get('collaboration_score', 0)}/100

Please provide:
1. An overall assessment of their study journey (2-3 sentences)
2. 2 long-term recommendations for academic success
3. A prediction of their progress if they maintain current habits
4. One key metric they should focus on improving

Be encouraging but honest."""

        import asyncio
        response = await asyncio.to_thread(self._bot.send_message, prompt, self.default_model)
        
        lines = response.split('\n')
        
        assessment = "Here's an analysis of your overall academic journey so far."
        long_term_recommendations = []
        progress_prediction = "Consistent participation leads to better outcomes."
        key_metric = "engagement_rate"
        
        current_section = None
        for line in lines:
            line_lower = line.lower().strip()
            if 'assessment' in line_lower:
                current_section = 'assessment'
            elif 'long-term' in line_lower or 'recommend' in line_lower:
                current_section = 'recommendations'
            elif 'prediction' in line_lower:
                current_section = 'prediction'
            elif 'metric' in line_lower:
                current_section = 'metric'
            elif line and current_section:
                if current_section == 'assessment' and len(line) > 10:
                    assessment = line
                elif current_section == 'recommendations' and line.startswith('-'):
                    long_term_recommendations.append(line[1:].strip())
                elif current_section == 'prediction' and len(line) > 5:
                    progress_prediction = line
                elif current_section == 'metric' and len(line) > 3:
                    key_metric = line.strip()
        
        return {
            "assessment": assessment,
            "long_term_recommendations": long_term_recommendations[:2],
            "progress_prediction": progress_prediction,
            "key_metric_to_focus": key_metric
        }
    
    def _get_icon_for_context(self, context: str) -> str:
        icons = {
            "study_time": "schedule",
            "group_match": "groups",
            "resource": "library_books",
            "general": "school"
        }
        return icons.get(context, "lightbulb")
    
    async def upload_and_summarize_file(self, file_path: str) -> str:
        """Upload and summarize a file using the bot's file processing capability"""
        import asyncio
        command = f"/upload {file_path}"
        summary = await asyncio.to_thread(self._bot.handle_file_upload, command, self.default_model)
        return summary


# Singleton instance
ai_service = AIService()