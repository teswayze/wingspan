import random

from wingspan.player import Player


class RandomBot(Player):
    def __init__(self):
        self._name = f'Random-{random.randint(1_000_000, 9_999_999)}'

    def name(self) -> str:
        return self._name

    def decide(self, prompt, options):
        for option in options:
            assert hasattr(option, 'name') and isinstance(option.name, str), f"Bad type in {options}"
        assert len(options) >= 2, f"Only {len(options)} options"
        return random.choice(options)
