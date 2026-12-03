"""Launch test backend on port 8000 connected to pakfind_test with console email/sms."""
import os
import sys
import uvicorn
import logging

env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env.test_run")
cfg = {}
with open(env_path) as f:
    for line in f:
        line = line.strip()
        if line and "=" in line:
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()

if not cfg.get("TEST_DATABASE_URL") or "pakfind_test" not in cfg["TEST_DATABASE_URL"] or "pakfind_dev" in cfg["TEST_DATABASE_URL"]:
    raise RuntimeError("Refused: TEST_DATABASE_URL must target pakfind_test, never pakfind_dev.")

os.environ["DATABASE_URL"] = cfg["TEST_DATABASE_URL"]
os.environ["POSTGRES_DB"] = "pakfind_test"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["SMS_BACKEND"] = "console"
os.environ["PAYMENT_GATEWAY"] = "disabled"

log_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "api_e2e.log")
# Clear previous log
with open(log_file, "w") as f:
    f.write("")

# Configure root logger to output to log_file as well as stderr
file_handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
file_handler.setLevel(logging.INFO)
formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
file_handler.setFormatter(formatter)
logging.getLogger().addHandler(file_handler)
logging.getLogger().setLevel(logging.INFO)

# Also intercept standard print / console log if needed
class TeeWriter:
    def __init__(self, original, file_obj):
        self.original = original
        self.file = file_obj
    def write(self, s):
        self.original.write(s)
        self.file.write(s)
        self.file.flush()
    def flush(self):
        self.original.flush()
        self.file.flush()
    def isatty(self):
        return False

f_out = open(log_file, "a", encoding="utf-8")
sys.stdout = TeeWriter(sys.stdout, f_out)
sys.stderr = TeeWriter(sys.stderr, f_out)

if __name__ == "__main__":
    from app.main import app
    print("Starting E2E backend server on http://127.0.0.1:8000 targeting pakfind_test...")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
