import requests

def test_metrics():
    url = "http://localhost:3019/api/dashboard/metrics"
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        print("Metrics API Response:")
        print(r.json())
    except Exception as e:
        print(f"Failed to query metrics API: {e}")

if __name__ == "__main__":
    test_metrics()
