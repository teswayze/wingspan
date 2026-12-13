import random
import time

from wingspan.player import Player


class RandomBot(Player):
    def __init__(self, name: str = "Random"):
        self._name = name
        self._total_time = 0.0

    def name(self) -> str:
        return self._name

    def total_time(self):
        return self._total_time

    def decide(self, prompt, options):
        start = time.perf_counter()
        choice = random.choice(options)
        self._total_time += time.perf_counter() - start
        return choice
