import unittest
from pathlib import Path

class SourceSyntaxTests(unittest.TestCase):
    def test_application_and_data_modules_compile(self):
        root=Path(__file__).resolve().parents[1]
        files=[root/"app.py",*sorted((root/"data").glob("*.py"))]
        for path in files:
            with self.subTest(path=str(path.relative_to(root))):
                source=path.read_text(encoding="utf-8")
                compile(source,str(path),"exec")

if __name__=="__main__": unittest.main()
