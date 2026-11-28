#!/usr/bin/env python3
"""
TAROT4.py
Automatic, non-deterministic Tarot readings based on cryptographic hashing.
Casts 3 consecutive independent decks per reading.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import List, Tuple
import hashlib
import sys
import os
import argparse
import urllib.request
from datetime import datetime, timezone

# ----- Optional color UI via rich -----
try:
    from rich.console import Console
    from rich.table import Table
    console = Console()
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False

TOTAL_DECKS = 1

# ----- Constants and Configuration -----
@dataclass(frozen=True)
class TarotCard:
    name: str
    is_major: bool

@dataclass(frozen=True)
class DrawnCard:
    card: TarotCard
    is_reversed: bool

class TarotDeck:
    MAJOR_ARCANA = [
        "The Fool", "The Magician", "The High Priestess", "The Empress", "The Emperor",
        "The Hierophant", "The Lovers", "The Chariot", "Strength", "The Hermit",
        "Wheel of Fortune", "Justice", "The Hanged Man", "Death", "Temperance",
        "The Devil", "The Tower", "The Star", "The Moon", "The Sun",
        "Judgement", "The World"
    ]
    SUITS = ["Wands", "Cups", "Swords", "Pentacles"]
    RANKS = ["Ace"] + [str(n) for n in range(2, 11)] + ["Page", "Knight", "Queen", "King"]

    def __init__(self):
        self.cards: List[TarotCard] = self._build_deck()

    def _build_deck(self) -> List[TarotCard]:
        deck = []
        for name in self.MAJOR_ARCANA:
            deck.append(TarotCard(name=name, is_major=True))
        for suit in self.SUITS:
            for rank in self.RANKS:
                name = f"{rank} of {suit}"
                deck.append(TarotCard(name=name, is_major=False))
        return deck

    def __len__(self) -> int:
        return len(self.cards)

# ----- Randomness Engine -----
def fetch_random_org_bytes(num_bytes: int = 32) -> bytes:
    """
    Fetch random bytes from random.org's unauthenticated HTTP integer API.
    Raises Exception on any network, quota, or data parsing error.
    """
    if num_bytes <= 0:
        return b""

    url = (
        f"https://www.random.org/integers/"
        f"?num={num_bytes}&min=0&max=255&col=1&base=10&format=plain&rnd=new"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "TAROT/5.0"}
    )
    with urllib.request.urlopen(req, timeout=5) as response:
        status_code = getattr(response, "status", None)
        if status_code is None and hasattr(response, "getcode"):
            status_code = response.getcode()
        if status_code not in (None, 200):
            raise RuntimeError(f"random.org returned HTTP {status_code}")

        raw = response.read()
        body = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        body = body.strip()

        if body.startswith("Error:"):
            raise RuntimeError(f"random.org error: {body}")

        numbers = [int(token) for token in body.split()]
        if len(numbers) != num_bytes or not all(0 <= n <= 255 for n in numbers):
            raise ValueError(f"Unexpected data received from random.org: expected {num_bytes} bytes")

        return bytes(numbers)

def get_random_bytes(num_bytes: int = 32) -> bytes:
    """
    Fetch true random bytes from random.org with OS randomness (os.urandom) fallback.
    """
    try:
        return fetch_random_org_bytes(num_bytes)
    except Exception:
        print(f"[Warning] Falling back to OS entropy for this deck...", file=sys.stderr)
        return os.urandom(num_bytes)

# ----- Hashing Engine -----
class ProtectiveHasher:
    PROTECTION_ITERATIONS = 888_888
    HASH_LENGTH = 32

    @staticmethod
    def derive_protected_bytes(base_bytes: bytes, salt_bytes: bytes) -> bytes:
        try:
            return hashlib.pbkdf2_hmac(
                'sha256', base_bytes, salt_bytes,
                ProtectiveHasher.PROTECTION_ITERATIONS,
                dklen=ProtectiveHasher.HASH_LENGTH
            )
        except Exception as e:
            print(f"Warning: Using fallback hashing method: {e}", file=sys.stderr)
            result = base_bytes
            for _ in range(ProtectiveHasher.PROTECTION_ITERATIONS):
                result = hashlib.sha256(result + salt_bytes).digest()
            return result[:ProtectiveHasher.HASH_LENGTH]

def hash_for_int(seed: bytes, salt: str) -> int:
    salt_bytes = salt.encode("utf-8")
    hashed_bytes = ProtectiveHasher.derive_protected_bytes(seed, salt_bytes)
    return int.from_bytes(hashed_bytes, 'big')

# ----- Reading Logic -----
class TarotReader:
    POSITION_LABELS = {
        1: ["The Situation"],
        3: ["Past", "Present", "Future"],
        #5: ["Card 1", "Card 2", "Card 3", "Card 4", "Card 5"],
        10: [
            "Present (Significator)", "Challenge (Crossing)", "Subconscious (Below)",
            "Recent Past (Behind)", "Conscious (Above)", "Near Future (Before You)",
            "Self", "Environment", "Hopes & Fears", "Outcome"
        ]
    }

    def __init__(self, seed: bytes, reversals_enabled: bool):
        self.deck = TarotDeck()
        self.seed = seed
        self.reversals_enabled = reversals_enabled

    def draw_cards(self, num_cards: int) -> List[DrawnCard]:
        drawn_cards: List[DrawnCard] = []
        available_cards = self.deck.cards.copy()

        for i in range(num_cards):
            if not available_cards:
                break

            # Determine card index
            card_salt = f"card-draw-{i}"
            card_index = hash_for_int(self.seed, card_salt) % len(available_cards)
            card = available_cards.pop(card_index)

            # Determine reversal
            is_reversed = False
            if self.reversals_enabled:
                reversal_salt = f"reversal-{i}"
                is_reversed = (hash_for_int(self.seed, reversal_salt) % 100) == 25

            drawn_cards.append(DrawnCard(card=card, is_reversed=is_reversed))

        return drawn_cards

    def display_reading(self, drawn_cards: List[DrawnCard], query: str, deck_num: int = 1, total_decks: int = 1):
        num_cards = len(drawn_cards)
        labels = self.POSITION_LABELS.get(num_cards, [])

        if RICH_AVAILABLE:
            title = f"Tarot Reading - Deck #{deck_num} (of {total_decks})" if total_decks > 1 else "Your Tarot Reading"
            table = Table(title=title, caption=f'For your query: "{query}"')
            table.add_column("#", justify="right", style="cyan")
            table.add_column("Position", style="cyan")
            table.add_column("Card", style="magenta")
            table.add_column("Orientation", style="green")

            for i, drawn_card in enumerate(drawn_cards):
                orientation = "Reversed" if drawn_card.is_reversed else "Upright"
                orient_style = "red" if drawn_card.is_reversed else "green"
                label = labels[i] if i < len(labels) else ""
                table.add_row(
                    str(i + 1),
                    label,
                    drawn_card.card.name,
                    f"[{orient_style}]{orientation}[/{orient_style}]"
                )
            console.print(table)
        else:
            header = f'--- Tarot Reading - Deck #{deck_num} (of {total_decks}) for: "{query}" ---' if total_decks > 1 else f'--- Tarot Reading for: "{query}" ---'
            print(header)
            for i, drawn_card in enumerate(drawn_cards):
                orientation = "Reversed" if drawn_card.is_reversed else "Upright"
                label = labels[i] if i < len(labels) else ""
                label_str = f"{label}: " if label else ""
                print(f"{i+1}. {label_str}{drawn_card.card.name} - {orientation}")

# ----- Main Application -----
def main():
    parser = argparse.ArgumentParser(
        description="Automatic, non-deterministic Tarot readings with 3 consecutive deck casts.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument('-q', '--query', required=True, help='Your sacred question for the reading.')
    parser.add_argument(
        '-n', '--num-cards',
        type=int,
        choices=[1, 3, 5, 10],
        default=3,
        help="Number of cards to draw per deck (1, 3, 5, or 10). Default is 3."
    )
    parser.add_argument(
        '-r', '--reversals',
        action='store_true',
        help='Enable card reversals in the reading.'
    )
    args = parser.parse_args()

    if RICH_AVAILABLE:
        console.print(f"[bold purple]Tarot Divination for:[/bold purple] '{args.query}'")
        console.print(f"[dim]Initiating a deck casting ({args.num_cards} cards each)...[/dim]\n")
    else:
        print(f"Tarot Divination for: '{args.query}'")
        print(f"Initiating a deck casting ({args.num_cards} cards each)...\n")

    # --- Cast 3 consecutive decks ---
    for deck_num in range(1, TOTAL_DECKS + 1):
        # 1. Regenerate time & seed for this deck's unique run
        timestamp = datetime.now().astimezone().isoformat(timespec='seconds')
        random_entropy = get_random_bytes(32)
        seed = hashlib.sha256(random_entropy + f"{args.query}|{deck_num}".encode('utf-8')).digest()

        # 2. Derive unique authentication hash for this cast
        auth_hash = ProtectiveHasher.derive_protected_bytes(seed, b"tarot-auth")
        auth_string = auth_hash.hex()[:8].upper()

        if RICH_AVAILABLE:
            console.rule(f"[bold cyan]Deck #{deck_num} of {TOTAL_DECKS}[/bold cyan]")
            console.print(f"[dim]Time:[/dim] {timestamp}")
            console.print(f"[dim]Auth:[/dim] [bold green]{auth_string}[/bold green]")
            with console.status(f"[bold cyan]Drawing cards for Deck #{deck_num} from the ether...[/bold cyan]"):
                # 3. Spin up fresh deck & hashing draw cycle
                reader = TarotReader(seed=seed, reversals_enabled=args.reversals)
                drawn_cards = reader.draw_cards(args.num_cards)
        else:
            print(f"=== Deck #{deck_num} of {TOTAL_DECKS} ===")
            print(f"Time: {timestamp}")
            print(f"Auth: {auth_string}")
            print(f"Drawing cards for Deck #{deck_num}...")
            reader = TarotReader(seed=seed, reversals_enabled=args.reversals)
            drawn_cards = reader.draw_cards(args.num_cards)

        print()
        reader.display_reading(drawn_cards, args.query, deck_num=deck_num, total_decks=TOTAL_DECKS)
        print()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        if RICH_AVAILABLE:
            console.print("[bold red]⏹️ Reading canceled.[/bold red]")
        else:
            print("\nReading canceled.")
    except Exception as e:
        if RICH_AVAILABLE:
            console.print(f"[bold red]An unexpected error occurred: {e}[/bold red]")
        else:
            print(f"An unexpected error occurred: {e}")
