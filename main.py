"""Entry point for hosting panels (Wispbyte, etc.) that start main.py."""

import runpy

if __name__ == "__main__":
    runpy.run_path("bot.py", run_name="__main__")
