"""
Reproducibilidad: fija la semilla de los generadores aleatorios de Python y NumPy.

Uso (primera celda de cada notebook, después de los imports):

    from src.reproducibility import set_seed
    rng = set_seed()          # usa SEED de src/config.py (123)

Qué cubre y qué no:
- random (Python) y np.random (estado global). pandas .sample() sin random_state usa
  este estado global, así que también queda fijado.
- Devuelve un np.random.Generator nuevo (rng). Es la forma recomendada en NumPy
  moderno: rng.choice(...), rng.integers(...). np.random.seed() NO afecta a los
  generadores creados con np.random.default_rng(), por eso se devuelve uno ya sembrado.
- Lo aleatorio en PostgreSQL va aparte: TABLESAMPLE ... REPEATABLE (SEED) o setseed().
- Librerías de modelos (scikit-learn, implicit, LightGBM…): pasarles random_state=SEED.
"""

import os
import random

import numpy as np

from src.config import SEED


def set_seed(seed: int = SEED) -> np.random.Generator:
    """Fija la semilla de random y NumPy, y devuelve un Generator de NumPy sembrado."""
    # Solo afecta a procesos hijos (p. ej. workers); el hash del proceso actual ya está fijado al arrancar.
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    return np.random.default_rng(seed)
