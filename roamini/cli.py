"""Chat in the terminal: python -m roamini.cli ["message" "follow-up" ...]"""
import asyncio
import sys

from .pipeline import Pipeline


async def main(messages: list[str]) -> None:
    bot, sid = Pipeline(), None
    for message in messages or iter(lambda: input("\nYou: "), ""):
        if messages:
            print(f"\nYou: {message}")
        out = await bot.handle(message, sid)
        sid = out["session_id"]
        print(f"Roamini [{out['outcome']}, {out['ms']} ms, {out['tokens']} tokens]: {out['reply']}")
        for c in out["cards"]:
            print(f"  - {c['name']} | {c['area']} | {c['cost']} | {c['walk']} | best: {c['best_time']} | {c['tip']}")
        for t in out["trace"]:
            print(f"      · {t['step']}: {t['detail']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
