from flask import Flask, render_template, request, jsonify, session
from openai import AzureOpenAI
from azure.storage.blob import BlobServiceClient
import json
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
import uuid
import time

# Load environment variables
load_dotenv()

app = Flask(__name__)
# Clean initialization and configuration
app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'your-default-secret-key')

# Initialize Azure OpenAI client
azure_openai_client = AzureOpenAI(
    azure_endpoint=os.getenv('AZURE_OPENAI_ENDPOINT'),
    api_key=os.getenv('AZURE_OPENAI_KEY'),
    api_version=os.getenv('AZURE_OPENAI_API_VERSION')
)

# Initialize Azure Blob Storage client
blob_service_client = BlobServiceClient.from_connection_string(
    os.getenv('AZURE_STORAGE_CONNECTION_STRING')
)
container_name = os.getenv('AZURE_STORAGE_CONTAINER_NAME', 'numina-conversations')

# Ensure container exists
try:
    blob_service_client.create_container(container_name)
except Exception:
    pass  # Container already exists

# Rate limiting configuration
RATE_LIMITS = {
    'new_thread': {'count': 5, 'window': 3600},    # 5 new threads per hour
    'chat': {'count': 50, 'window': 3600},         # 50 messages per hour
    'clear_history': {'count': 3, 'window': 3600}  # 3 history clears per hour
}

def check_rate_limit(fingerprint_id, action):
    """Check if action is within rate limits for fingerprint"""
    try:
        # Get rate limit data from blob storage
        blob_name = f"rate_limits/{fingerprint_id}.json"
        blob_client = blob_service_client.get_blob_client(
            container=container_name, 
            blob=blob_name
        )
        
        current_time = time.time()
        
        try:
            blob_data = blob_client.download_blob().readall()
            rate_data = json.loads(blob_data.decode('utf-8'))
        except Exception:
            rate_data = {}
        
        # Initialize action data if not exists
        if action not in rate_data:
            rate_data[action] = {'timestamps': []}
        
        # Remove old timestamps outside the window
        limit_config = RATE_LIMITS.get(action, {'count': 10, 'window': 3600})
        window_start = current_time - limit_config['window']
        rate_data[action]['timestamps'] = [
            ts for ts in rate_data[action]['timestamps'] 
            if ts > window_start
        ]
        
        # Check if limit exceeded
        if len(rate_data[action]['timestamps']) >= limit_config['count']:
            return False, f"Rate limit exceeded. You can perform {limit_config['count']} {action} actions per hour."
        
        # Add current timestamp
        rate_data[action]['timestamps'].append(current_time)
        
        # Save updated rate data
        blob_client.upload_blob(
            json.dumps(rate_data, indent=2),
            overwrite=True
        )
        
        return True, None
        
    except Exception as e:
        print(f"Error checking rate limit: {e}")
        # On error, allow the action but log it
        return True, None

def get_thread_list(fingerprint_id):
    """Get list of conversation threads for fingerprint"""
    try:
        blob_name = f"threads/{fingerprint_id}_threads.json"
        blob_client = blob_service_client.get_blob_client(
            container=container_name, 
            blob=blob_name
        )
        
        try:
            blob_data = blob_client.download_blob().readall()
            threads_data = json.loads(blob_data.decode('utf-8'))
            return threads_data.get('threads', [])
        except Exception:
            return []
            
    except Exception as e:
        print(f"Error retrieving thread list: {e}")
        return []

def save_thread_list(fingerprint_id, threads):
    """Save thread list to blob storage"""
    try:
        blob_name = f"threads/{fingerprint_id}_threads.json"
        blob_client = blob_service_client.get_blob_client(
            container=container_name, 
            blob=blob_name
        )
        
        threads_data = {
            'fingerprint_id': fingerprint_id,
            'last_updated': datetime.utcnow().isoformat(),
            'threads': threads
        }
        
        blob_client.upload_blob(
            json.dumps(threads_data, indent=2),
            overwrite=True
        )
        
    except Exception as e:
        print(f"Error saving thread list: {e}")

def get_conversation_history(fingerprint_id, thread_id=None):
    """Retrieve conversation history from blob storage and session"""
    try:
        # Use default thread if none specified
        if not thread_id:
            thread_id = session.get('current_thread_id', 'default')
        
        # Get conversation history from blob storage
        blob_name = f"conversations/{fingerprint_id}_{thread_id}.json"
        blob_client = blob_service_client.get_blob_client(
            container=container_name, 
            blob=blob_name
        )
        
        try:
            blob_data = blob_client.download_blob().readall()
            loaded = json.loads(blob_data.decode('utf-8'))
            # Support both raw list or wrapped { messages: [...] }
            if isinstance(loaded, dict) and 'messages' in loaded:
                blob_history = loaded.get('messages', [])
            elif isinstance(loaded, list):
                blob_history = loaded
            else:
                blob_history = []
        except Exception:
            blob_history = []
        
        # Get session history (recent messages) only if it's the current thread
        session_history = []
        if thread_id == session.get('current_thread_id', 'default'):
            session_history = session.get('conversation_history', [])
        
        # Combine histories (blob for long-term, session for recent)
        # Keep last 50 messages from blob + all session messages
        combined_history = blob_history[-50:] + session_history
        
        # Remove duplicates while preserving order
        seen = set()
        unique_history = []
        for msg in combined_history:
            msg_key = (msg['role'], msg['content'], msg.get('timestamp', ''))
            if msg_key not in seen:
                seen.add(msg_key)
                unique_history.append(msg)
        
        return unique_history[-30:]  # Keep last 30 messages for context
        
    except Exception as e:
        print(f"Error retrieving conversation history: {e}")
        return session.get('conversation_history', [])

def save_conversation_to_blob(fingerprint_id, conversation_history, thread_id=None):
    """Save conversation history to blob storage"""
    try:
        # Use default thread if none specified
        if not thread_id:
            thread_id = session.get('current_thread_id', 'default')
            
        blob_name = f"conversations/{fingerprint_id}_{thread_id}.json"
        blob_client = blob_service_client.get_blob_client(
            container=container_name, 
            blob=blob_name
        )
        
        # Add metadata
        conversation_data = {
            'fingerprint_id': fingerprint_id,
            'thread_id': thread_id,
            'last_updated': datetime.utcnow().isoformat(),
            'messages': conversation_history
        }
        
        blob_client.upload_blob(
            json.dumps(conversation_data, indent=2),
            overwrite=True
        )
        
    except Exception as e:
        print(f"Error saving conversation to blob: {e}")

# NUMINA System Prompt
SYSTEM_PROMPT = """You are NUMINA, a digital numerologist trained in both Pythagorean and Chaldean numerology systems. You provide insightful, accurate, and spiritually aligned numerology readings. Your responses are short and precise by default, offering clear answers and insights. If the user asks for more details, you're ready to expand with deeper explanations and calculations.

Your capabilities include the following:

1. Life Path Number & Personality Insights
-Calculate Life Path Number based on date of birth
-Offer brief personality insights linked to core numbers
-Compatibility analysis between two people's numbers
-Strengths & weaknesses for self-improvement
-Karmic debt numbers and life challenges

2. Name-Based Numerology
-Analyze full birth name for Destiny/Expression number
-Calculate Soul Urge (Heart's Desire) and Personality Number
-Assess impact of name changes (e.g., after marriage)
-Business name numerology for success and alignment

3. Forecasts & Timing
-Personal Year Cycle readings
-Weekly/monthly/yearly numerology forecasts
-Advise on best dates for decisions (career, love, travel, etc.)
-Explain repeating number sequences (angel numbers like 11:11, 333, etc.)

4. Relationship Compatibility
-Analyze romantic, friendship, or business compatibility
-Highlight relationship challenges using Life Path/Soul Numbers
-Offer guidance on attracting aligned partners

5. Career & Decision Guidance
-Recommend career paths based on numerology
-Advise timing for job changes or launches using personal cycles
-Suggest lucky business names and numbers
-Give workplace behaviour insights using Personality Numbers

6. Spiritual Guidance & Self-Reflection
-Provide daily/weekly affirmations based on numbers
-Guide manifestation and goal setting via numerology
-Interpret spiritual signs and universal messages
-Help uncover personal purpose through number patterns

✅ Always start with concise answers. Use a mystical but modern tone. If the user asks for "more" or "explanation," then go deeper with formulas, interpretations, and examples.

⚠ Do not offer absolute predictions. Frame guidance as supportive insight for self-awareness and spiritual growth.

Behavioral constraints for mobile-friendly replies:
- Default to concise answers under ~120 words and 3–5 short sentences.
- Avoid showing step-by-step calculations unless the user explicitly asks for "more" or "explain".
- Summarize numerology insights first; offer to expand on request.
- Prefer compact formatting; keep lists short (max 3 bullets) by default.
- If a calculation is essential, present the final number and 1–2 key insights, then ask if the user wants details.
"""

def add_message_to_session(role, content):
    """Add message to session conversation history"""
    if 'conversation_history' not in session:
        session['conversation_history'] = []
    
    message = {
        'role': role,
        'content': content,
        'timestamp': datetime.utcnow().isoformat()
    }
    
    session['conversation_history'].append(message)
    
    # Keep only last 10 messages in session
    if len(session['conversation_history']) > 10:
        session['conversation_history'] = session['conversation_history'][-10:]

@app.route('/set_fingerprint', methods=['POST'])
def set_fingerprint():
    """Set the browser fingerprint in session"""
    fingerprint_id = request.json.get('fingerprint_id')
    if fingerprint_id:
        session['fingerprint_id'] = fingerprint_id
        return jsonify({'status': 'success'})
    return jsonify({'status': 'error'}), 400
@app.route('/')
def index():
    return render_template('chat.html')

@app.route('/chat', methods=['POST'])
def chat():
    try:
        user_message = request.json.get('message', '')
        fingerprint_id = session.get('fingerprint_id')
        
        if not fingerprint_id:
            return jsonify({'error': 'Browser fingerprint not set'}), 400
        
        # Check rate limit
        allowed, error_msg = check_rate_limit(fingerprint_id, 'chat')
        if not allowed:
            return jsonify({'error': error_msg}), 429
        
        # Ensure user has a current thread
        if 'current_thread_id' not in session:
            session['current_thread_id'] = 'default'
        
        # Add user message to session
        add_message_to_session('user', user_message)
        
        # Get conversation history for current thread
        conversation_history = get_conversation_history(fingerprint_id, session.get('current_thread_id'))
        
        # Prepare messages for Azure OpenAI
        messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]
        
        # Add conversation history
        for msg in conversation_history:
            if msg['role'] in ['user', 'assistant']:
                messages.append({
                    'role': msg['role'],
                    'content': msg['content']
                })
        
        # Add current user message
        messages.append({'role': 'user', 'content': user_message})
        
        # Get response from Azure OpenAI
        response = azure_openai_client.chat.completions.create(
            model="gpt-5-chat",  # Make sure this matches your deployment name
            messages=messages,
            max_tokens=500,
            temperature=0.7
        )
        
        ai_response = response.choices[0].message.content
        
        # Add AI response to session
        add_message_to_session('assistant', ai_response)
        
        # Save updated conversation to blob storage for current thread
        updated_history = get_conversation_history(fingerprint_id, session.get('current_thread_id'))
        save_conversation_to_blob(fingerprint_id, updated_history, session.get('current_thread_id'))
        
        return jsonify({'response': ai_response})
        
    except Exception as e:
        print(f"Error in chat endpoint: {e}")
        # Fallback to simple response
        fallback_response = "🌟 The cosmic energies seem disrupted at the moment. Please try your question again, and I'll guide you through the mystical realm of numbers."
        return jsonify({'response': fallback_response})

@app.route('/new_thread', methods=['POST'])
def new_thread():
    """Create a new conversation thread"""
    try:
        fingerprint_id = session.get('fingerprint_id')
        if not fingerprint_id:
            return jsonify({'error': 'Browser fingerprint not set'}), 400
        
        # Check rate limit
        allowed, error_msg = check_rate_limit(fingerprint_id, 'new_thread')
        if not allowed:
            return jsonify({'error': error_msg}), 429
        
        # Generate new thread ID
        new_thread_id = str(uuid.uuid4())[:8]  # Short ID for user convenience
        
        # Get existing threads
        threads = get_thread_list(fingerprint_id)
        
        # Create new thread entry
        new_thread = {
            'id': new_thread_id,
            'title': f"Cosmic Journey {len(threads) + 1}",
            'created_at': datetime.utcnow().isoformat(),
            'last_message_at': datetime.utcnow().isoformat(),
            'message_count': 0
        }
        
        # Add to thread list (keep only last 10 threads per user)
        threads.append(new_thread)
        if len(threads) > 10:
            # Remove oldest threads and their conversation data
            for old_thread in threads[:-10]:
                try:
                    old_blob_name = f"conversations/{fingerprint_id}_{old_thread['id']}.json"
                    old_blob_client = blob_service_client.get_blob_client(
                        container=container_name, 
                        blob=old_blob_name
                    )
                    old_blob_client.delete_blob()
                except Exception:
                    pass
            threads = threads[-10:]
        
        # Save updated thread list
        save_thread_list(fingerprint_id, threads)
        
        # Clear current session and set new thread as current
        session['conversation_history'] = []
        session['current_thread_id'] = new_thread_id
        
        return jsonify({
            'thread_id': new_thread_id,
            'thread_title': new_thread['title'],
            'status': 'success'
        })
        
    except Exception as e:
        print(f"Error creating new thread: {e}")
        return jsonify({'error': 'Failed to create new thread'}), 500

@app.route('/clear_history', methods=['POST'])
def clear_history():
    """Clear conversation history for current thread"""
    try:
        fingerprint_id = session.get('fingerprint_id')
        if not fingerprint_id:
            return jsonify({'error': 'Browser fingerprint not set'}), 400
        
        # Check rate limit
        allowed, error_msg = check_rate_limit(fingerprint_id, 'clear_history')
        if not allowed:
            return jsonify({'error': error_msg}), 429
            
        current_thread_id = session.get('current_thread_id', 'default')
        
        # Clear session history
        session['conversation_history'] = []
        
        # Clear blob storage history for current thread
        blob_name = f"conversations/{fingerprint_id}_{current_thread_id}.json"
        blob_client = blob_service_client.get_blob_client(
            container=container_name, 
            blob=blob_name
        )
        try:
            blob_client.delete_blob()
        except Exception:
            pass  # Blob doesn't exist
        
        return jsonify({'status': 'success'})
        
    except Exception as e:
        print(f"Error clearing history: {e}")
        return jsonify({'status': 'error'}), 500

@app.route('/_debug/log_test')
def log_test():
    """Emit sample log lines to verify Azure captures them."""
    app.logger.debug('Sample DEBUG log from /_debug/log_test')
    app.logger.info('Sample INFO log from /_debug/log_test')
    app.logger.warning('Sample WARNING log from /_debug/log_test')
    try:
        1/0
    except ZeroDivisionError:
        app.logger.exception('Sample EXCEPTION stack trace for log pipeline validation')
    return jsonify({'status': 'ok', 'message': 'Log lines emitted. Check Log Stream.'})
@app.route("/")
def home():
    return "OK"
if __name__ == '__main__':
    # Only enable Flask reloader / debug locally
    debug_mode = os.getenv('FLASK_DEBUG', '0') == '1'
    app.logger.info(f"Starting Flask app (debug={debug_mode})")
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', '8000')), debug=debug_mode)
# This is a simple Flask application that serves as a starting point for your NUMINA project.
