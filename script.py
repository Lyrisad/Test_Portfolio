# Remplacez ce contenu par votre script.
import requests

print(requests.get("https://www.cloudflare.com/cdn-cgi/trace", timeout=15).text)
