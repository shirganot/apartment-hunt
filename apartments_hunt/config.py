import os

from dotenv import load_dotenv

load_dotenv()

MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "3"))
LAUNCH_DELAY = float(os.environ.get("LAUNCH_DELAY", "2.0"))
MAX_POSTS = int(os.environ.get("MAX_POSTS", "50"))
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "100"))
