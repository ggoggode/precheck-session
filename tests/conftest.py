import os
import tempfile

# 테스트가 저장소 폴더에 sessions.sqlite3를 만들지 않게 임시 파일을 쓴다 (api를 import하기 전에)
os.environ.setdefault("SESSION_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="precheck-session-"), "sessions.sqlite3"))
os.environ.setdefault("OPENAI_API_KEY", "test")
