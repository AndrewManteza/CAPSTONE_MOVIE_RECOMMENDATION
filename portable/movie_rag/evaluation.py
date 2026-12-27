"""Retrieval evaluation, ported from RAG_Evaluation_Capstone.ipynb.

Same 38-question golden set and the same metrics, so numbers are directly
comparable with the Databricks run (precision@3 0.018, hit rate@3 0.053):
  precision@k = expected titles found in the top k / k, averaged over questions
  hit_rate@k  = share of questions with at least one expected title in the top k
"""

from collections.abc import Callable

# (question, expected titles, category)
GOLDEN_SET: list[tuple[str, list[str], str]] = [
    ("Recommend a mind-bending heist movie that takes place inside dreams", ["Inception"], "sci-fi"),
    ("What is a good movie about living in a computer simulation?", ["The Matrix"], "sci-fi"),
    ("Suggest an animated movie about toys that come to life", ["Toy Story"], "animation"),
    ("An animated fish searching the ocean for his lost son", ["Finding Nemo"], "animation"),
    ("A coming-of-age story about a young lion cub becoming king", ["The Lion King"], "animation"),
    ("Dinosaurs brought back to life in a theme park gone wrong", ["Jurassic Park"], "adventure"),
    ("A prison drama based on a Stephen King story about hope", ["The Shawshank Redemption"], "drama"),
    ("A mafia classic where a character gets an offer he cannot refuse", ["The Godfather"], "crime"),
    ("A nonlinear crime movie by Quentin Tarantino about hitmen", ["Pulp Fiction"], "crime"),
    ("A man with a low IQ tells the story of his extraordinary life", ["Forrest Gump"], "drama"),
    ("A superhero movie where Batman faces the Joker", ["The Dark Knight"], "action"),
    ("Astronauts search for a new home for humanity beyond a wormhole", ["Interstellar"], "sci-fi"),
    ("Superheroes team up to defend New York from an alien invasion", ["The Avengers"], "action"),
    ("A romance on a ship that sinks on its maiden voyage", ["Titanic"], "romance"),
    ("A Roman general becomes a gladiator to avenge his family", ["Gladiator"], "action"),
    (
        "An FBI trainee hunts a serial killer with help from an imprisoned cannibal",
        ["The Silence of the Lambs"],
        "thriller",
    ),
    ("A teenager travels through time in a DeLorean", ["Back to the Future"], "sci-fi"),
    ("A cyborg assassin is sent back in time to kill a woman", ["The Terminator"], "sci-fi"),
    ("The crew of a commercial spaceship is hunted by an alien creature", ["Alien"], "horror"),
    ("A cop is trapped in a skyscraper during a Christmas party", ["Die Hard"], "action"),
    ("A boy is accidentally left behind by his family at Christmas", ["Home Alone"], "comedy"),
    ("A princess with ice powers freezes her kingdom", ["Frozen"], "animation"),
    ("An ogre goes on a quest to rescue a princess", ["Shrek"], "animation"),
    ("An old man ties balloons to his house and flies to South America", ["Up"], "animation"),
    ("A robot left behind cleans up an abandoned Earth", ["WALL·E", "WALL-E"], "animation"),
    (
        "Friends try to find their missing friend after a wild bachelor party in Vegas",
        ["The Hangover"],
        "comedy",
    ),
    ("A high school comedy about a clique of popular mean girls", ["Mean Girls"], "comedy"),
    ("A romance where an old man reads a notebook about a past love", ["The Notebook"], "romance"),
    ("A musical about an aspiring actress and a jazz pianist in Los Angeles", ["La La Land"], "romance"),
    ("A writer descends into madness in an isolated snowy hotel", ["The Shining"], "horror"),
    ("The classic Hitchcock horror with the famous shower scene", ["Psycho"], "horror"),
    ("A killer wearing a ghost face mask stalks teenagers", ["Scream"], "horror"),
    ("A post-apocalyptic chase across a desert wasteland", ["Mad Max: Fury Road"], "action"),
    ("A retired hitman goes on a rampage after someone kills his dog", ["John Wick"], "action"),
    ("An amnesiac man discovers he is a trained assassin", ["The Bourne Identity"], "thriller"),
    ("James Bond plays high-stakes poker to bankrupt a terrorist financier", ["Casino Royale"], "thriller"),
    ("A hobbit sets out on a journey to destroy a powerful ring", ["The Lord of the Rings"], "adventure"),
    ("A farm boy joins a rebellion against an evil galactic empire", ["Star Wars"], "sci-fi"),
]


def evaluate(
    retrieve_titles: Callable[[str], list[str]],
    k: int = 3,
    golden_set: list[tuple[str, list[str], str]] = GOLDEN_SET,
) -> dict:
    rows = []
    for question, expected, category in golden_set:
        retrieved = retrieve_titles(question)[:k]
        wanted = {t.lower() for t in expected}
        hits = sum(1 for t in retrieved if t.lower() in wanted)
        rows.append(
            {
                "question": question,
                "category": category,
                "expected": expected,
                "retrieved": retrieved,
                "hits": hits,
                "precision_at_k": hits / k,
                "hit": hits > 0,
            }
        )
    n = len(rows)
    return {
        "k": k,
        "questions": n,
        "precision_at_k": sum(r["precision_at_k"] for r in rows) / n if n else 0.0,
        "hit_rate_at_k": sum(r["hit"] for r in rows) / n if n else 0.0,
        "rows": rows,
    }
