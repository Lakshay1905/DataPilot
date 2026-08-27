import sys
from pathlib import Path

# Allow `import config`, `import database`, `import ai`, etc. from tests/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
