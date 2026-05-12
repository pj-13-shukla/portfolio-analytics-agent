"""
test.py
-------
Lists all available Gemini models for your API key.
"""

from google import genai

# -- Paste your API key here --
API_KEY = "AIzaSyAZUPdINd8QM_ToPQuD4eHHsyf7e7VCHL8"
# ------------------------------

def list_models():
    print("Fetching available models...")
    print("-" * 40)

    try:
        client = genai.Client(api_key=API_KEY)
        models = client.models.list()

        print("Available models:")
        for model in models:
            print(" -", model.name)

        print("-" * 40)
        print("Copy one of these model names and we will use it.")

    except Exception as e:
        print("FAILED! Error:", e)


if __name__ == "__main__":
    list_models()