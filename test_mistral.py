import requests
import json

MISTRAL_URL = "http://122.163.121.176:3038/api/generate"
MODEL_NAME = "mistral:latest"

def test_mistral():
    prompt = "Respond with only a JSON list of three numbers. Example: [1, 2, 3]."
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False
    }
    try:
        response = requests.post(MISTRAL_URL, json=payload, timeout=20)
        print("Status Code:", response.status_code)
        print("Response JSON keys:", response.json().keys())
        print("Response Content:")
        print(response.json()["response"])
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    test_mistral()
