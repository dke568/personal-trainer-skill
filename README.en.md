# Science-based coach

[Русский](README.md) · [Single-file prompt](COACH.en.md) · [Release history](CHANGELOG.md)

Start a new chat, attach **COACH.en.md** and say “Learn about my training, help me choose a goal, plan my first week and keep a summary in this chat.” Ask for a handoff before switching chats. The standalone prompt is a compact introduction. The complete reference library is mainly in Russian. Ask your agent to explain it in your language.

## Keep a personal diary

Use an **independent private** repository, owned by you. A public fork is suitable for contributing to shared methods. Never put personal records in it. On the [public template](https://github.com/dke568/science-based-coach) choose **Use this template → Create a new repository**. Set it to **Private** and include only the default branch. Otherwise extract the [blank release](https://github.com/dke568/science-based-coach/archive/refs/heads/main.zip) and run this from its root with Python 3.10+, Git and an authenticated GitHub CLI.

```sh
python coach-core/setup.py --name my-coach --out ../my-coach --create-private
```

Give a write-capable agent access to **your** copy only. Ask it to read [AGENTS.md](AGENTS.md), verify the owner and repository, use the existing journal or start a blank one and save your authorized training reports. Never paste credentials. With read-only access ask for a portable summary.

Ask the agent to check for updates, review the differences and authorize installation when ready. Local commands are `python coach.py version` and `python coach.py check`. The updater leaves settings and diary files intact. Keep recovery archives private. [Operations](coach-core/protocol.md) · [Credits](ATTRIBUTION.md)
