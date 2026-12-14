import os, json, subprocess, urllib.request

tag = os.environ.get("TAG_NAME", "v1.0.0")
url = os.environ.get("REPO_URL", "")
webhook = os.environ.get("WEBHOOK_URL", "").strip()

msg = subprocess.check_output(["git", "tag", "-l", "--format=%(contents)", tag], text=True).strip()
if not msg:
    msg = "Обновление системы без дополнительного описания."

payload = {
    "username": "Founder Of Souls | Летопись обновлений",
    "embeds": [{
        "title": f"Обновление системы — {tag}",
        "description": msg,
        "url": url,
        "color": 15844367,
        "footer": {"text": "Founder Of Souls • GitHub Release"}
    }]
}

req = urllib.request.Request(
    webhook,
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
)
urllib.request.urlopen(req)
print("Уведомление успешно отправлено в Discord!")
