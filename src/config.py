"""
Constantes del proyecto: una sola fuente de verdad para las fechas del split temporal (D-014).

Semanas de miércoles a martes, alineadas con el último día del dataset (martes 2020-09-22).
Ningún notebook ni script debe escribir estas fechas a mano: se importan desde aquí.
"""

from datetime import date

DATASET_START = date(2018, 9, 20)  # primer día con transacciones (jueves)
DATASET_END = date(2020, 9, 22)  # último día con transacciones (martes)

VAL_START = date(2020, 9, 9)  # validación: 2020-09-09 → 2020-09-15
VAL_END = date(2020, 9, 15)

TEST_START = date(2020, 9, 16)  # test: 2020-09-16 → 2020-09-22 · se mira UNA vez, al final
TEST_END = date(2020, 9, 22)

# Periodo de calentamiento (D-021): antes de esta fecha no hay cortes ni cohortes; solo historial.
FIRST_CUT = date(2019, 9, 18)  # primer miércoles en el que se puede poner una fecha de corte

# Ancla de las semanas para date_bin en SQL: cualquier miércoles sirve.
WEEK_ANCHOR = TEST_START

K = 12  # artículos recomendados por cliente 

SEED = 123  # semilla única para todo lo aleatorio (muestras, modelos); se aplica con src.reproducibility.set_seed()
