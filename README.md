# NUMINA Setup Guide

## Prerequisites

1. **Azure OpenAI Service**: You need an Azure subscription with OpenAI service enabled
2. **Azure Storage Account**: For storing conversation history
3. **Python Environment**: Python 3.8 or higher

## Azure OpenAI Setup

1. Create an Azure OpenAI resource in the Azure portal
2. Deploy a GPT-4o model (or your preferred model)
3. Note down:
   - Endpoint URL (e.g., `https://your-resource.openai.azure.com/`)
   - API Key
   - Deployment name for the model

## Azure Blob Storage Setup

1. Create an Azure Storage Account
2. Get the connection string from the portal
3. The application will automatically create a container named `numina-conversations`

## Environment Configuration

1. Copy the `.env` file and update with your values:

```env
# Azure OpenAI Configuration
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_KEY=your_api_key_here
AZURE_OPENAI_API_VERSION=2024-02-15-preview

# Azure Blob Storage Configuration
AZURE_STORAGE_CONNECTION_STRING=DefaultEndpointsProtocol=https;AccountName=...
AZURE_STORAGE_CONTAINER_NAME=numina-conversations

# Flask Configuration
FLASK_SECRET_KEY=your_secret_key_here
```

## Installation & Running

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Run the application:

```bash
python app.py
```

3. Open your browser to `http://localhost:5000`

## Features

- **Browser Fingerprinting**: Uses FingerprintJS to identify unique users
- **Conversation History**: Stores conversations in Azure Blob Storage
- **Session Management**: Maintains recent conversation context
- **Azure OpenAI Integration**: Powered by GPT-4o with numerology expertise
- **Responsive UI**: Cosmic-themed chat interface

## Security Notes

- Never commit your `.env` file to version control
- Use strong secret keys for Flask sessions
- Consider implementing rate limiting for production use
- Monitor Azure costs and usage

## Troubleshooting

1. **Fingerprint Issues**: The app falls back to timestamp-based IDs if FingerprintJS fails
2. **Azure Connectivity**: Check your connection strings and API keys
3. **Model Issues**: Ensure your model deployment name matches the code (update line in `app.py` if needed)

## Customization

- Modify the `SYSTEM_PROMPT` in `app.py` to adjust NUMINA's personality
- Adjust conversation history limits in the helper functions
- Customize the UI theme in `chat.html`
