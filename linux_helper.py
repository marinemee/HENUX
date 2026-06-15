import logging
import os
import re
import shlex
import subprocess
from typing import Any, Dict, List, Optional

# Prefer the newer `google.genai` package; fall back to `google.generativeai`.
try:
    import google.genai as genai  # type: ignore
    _USING_GOOGLE_GENAI = True
except Exception:
    import google.generativeai as genai  # type: ignore
    _USING_GOOGLE_GENAI = False
    print("Note: using deprecated 'google.generativeai' package. Consider installing 'google-genai'.")

# Load .env for local development if available
try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()
except Exception:
    pass


# Configuration
API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("API_KEY")
MODEL_NAME = "gemini-3.5-flash"

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GenaiModelAdapter:
    """Adapter to provide a compatible `generate_content(prompt)` API for
    different versions of the Google Gen AI SDK.
    """

    def __init__(self, client: Any, model_name: str):
        self._client = client
        self._model = model_name

    def generate_content(self, prompt: str) -> Any:
        # Try passing a single string, otherwise pass a list.
        try:
            resp = self._client.models.generate_content(model=self._model, contents=prompt)
        except TypeError:
            resp = self._client.models.generate_content(model=self._model, contents=[prompt])

        # Normalize to an object with `.text` attribute
        text = _extract_text_from_response(resp)

        class R:
            pass

        r = R()
        r.text = text
        return r


def _extract_text_from_response(resp: Any) -> str:
    # Common response shapes: object with `.text`, `.output`, `.candidates`, or plain dict
    if hasattr(resp, "text"):
        return resp.text
    if hasattr(resp, "output") and getattr(resp, "output"):
        first = resp.output[0]
        return getattr(first, "content", None) or getattr(first, "text", None) or str(first)
    if hasattr(resp, "candidates") and getattr(resp, "candidates"):
        cand = resp.candidates[0]
        return getattr(cand, "content", None) or getattr(cand, "text", None) or str(cand)
    if isinstance(resp, dict):
        if (c := resp.get("candidates")):
            c0 = c[0]
            if isinstance(c0, dict):
                return c0.get("content") or c0.get("text") or str(c0)
        if (o := resp.get("output")):
            o0 = o[0]
            if isinstance(o0, dict):
                return o0.get("content") or o0.get("text") or str(o0)
    return str(resp)


def init_ai_model(api_key: Optional[str]) -> Optional[Any]:
    """Initialize AI client and return a model-like object with generate_content()."""
    if not api_key:
        return None
    try:
        if _USING_GOOGLE_GENAI:
            client = genai.Client(api_key=api_key)
            return GenaiModelAdapter(client, MODEL_NAME)
        else:
            genai.configure(api_key=api_key)
            return genai.GenerativeModel(MODEL_NAME)
    except Exception as e:
        logger.warning("AI configuration failed (%s); running without AI.", e)
        return None


# Initialize model
model = init_ai_model(API_KEY)


# Command examples and blacklist
EXAMPLE_COMMANDS: Dict[str, List[str]] = {
    "ls": ["ls", "-la"],
    "pwd": ["pwd"],
    "whoami": ["whoami"],
    "date": ["date"],
    "uname": ["uname", "-a"],
    "ip": ["ip", "addr", "show"],
}

BLACKLIST_PATTERNS = [
    r"\brm\s+-rf\s+(/|\*|/\*)\b",
    r"\brm\s+-rf\b",
    r"\bmkfs\b",
    r"\bdd\b",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bpoweroff\b",
    r"\binit\s+0\b",
    r":\s*\(\)\s*\{\s*:\|:,&\}\s*;",
    r"\bchmod\s+-R\s+0{1,3}\s+/",
]


def is_dangerous(cmd_str: str) -> bool:
    s = cmd_str.strip()
    for p in BLACKLIST_PATTERNS:
        try:
            if re.search(p, s):
                return True
        except re.error:
            continue
    return False


def execute_command(cmd: Any) -> None:
    """Run a command (list or string) and print its output.

    This keeps existing CLI behavior. Use `run_command` in GUI to get output.
    """
    try:
        if isinstance(cmd, str):
            parts = shlex.split(cmd)
            if not parts:
                print("No command provided.")
                return
            command_to_run = parts
            display = cmd
        else:
            command_to_run = cmd
            display = " ".join(command_to_run)

        result = subprocess.run(command_to_run, capture_output=True, text=True, check=True)
        print(f"\n--- Output of '{display}' ---\n{result.stdout}")
    except Exception as e:
        print(f"Execution error: {e}")


def run_command_str(cmd_str: str) -> str:
    """Run a shell command string and return stdout/stderr text.

    This is a convenience for the GUI.
    """
    try:
        parts = shlex.split(cmd_str)
        if not parts:
            return ""
        proc = subprocess.run(parts, capture_output=True, text=True, check=False)
        return proc.stdout or proc.stderr or "(no output)"
    except Exception as e:
        return f"Execution error: {e}"


def get_ai_suggestion(user_query: str) -> str:
    """Return one key from EXAMPLE_COMMANDS or 'NONE'.

    If AI is available, ask the model; otherwise fall back to a simple keyword match.
    """
    prompt = (
        "You are a Linux assistant. The user will ask for help.\n"
        f"Only return one of these keys if appropriate: {list(EXAMPLE_COMMANDS.keys())}.\n"
        "If the request is not related to these, reply with 'NONE'.\n"
        "Do not add extra text or punctuation. Only output the key.\n\n"
        f"User Query: {user_query}"
    )

    if not model:
        q = user_query.lower()
        found = [k for k in EXAMPLE_COMMANDS if k in q]
        return found[0] if len(found) == 1 else "NONE"

    try:
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        logger.warning("AI request failed (%s); falling back to keyword matcher.", e)
        q = user_query.lower()
        found = [k for k in EXAMPLE_COMMANDS if k in q]
        return found[0] if len(found) == 1 else "NONE"


def main() -> None:
    print("--- Linux Learning Assistant ---")
    print("Available commands to learn: " + ", ".join(EXAMPLE_COMMANDS.keys()))

    while True:
        try:
            user_input = input("\nWhat do you want to do? (or type 'quit'): ")
        except (EOFError, KeyboardInterrupt):
            print('\nExiting...')
            break
        if user_input.lower() == 'quit':
            break

        suggestion = get_ai_suggestion(user_input)

        if suggestion in EXAMPLE_COMMANDS:
            try:
                confirm = input(f"AI suggests command: '{' '.join(EXAMPLE_COMMANDS[suggestion])}'. Execute? (y/n): ")
            except Exception:
                confirm = 'n'
            if confirm.lower() == 'y':
                execute_command(EXAMPLE_COMMANDS[suggestion])
            continue

        raw = user_input.strip()
        if not raw:
            continue

        if is_dangerous(raw):
            print("Refusing to run: command matches known destructive patterns.")
            continue

        try:
            confirm = input(f"Execute command '{raw}'? (y/n): ")
        except Exception:
            confirm = 'n'
        if confirm.lower() == 'y':
            execute_command(raw)


if __name__ == "__main__":
    main()