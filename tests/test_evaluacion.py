"""
Tests de src/evaluacion.py con datos dummy: no necesitan la base de datos.

Ejecutar desde la raíz del proyecto:  pytest
"""

import pandas as pd
import pytest

from src.evaluacion import ap_at_k, map_at_k


# ---------- ap_at_k: un cliente ----------

def test_ap_todo_acertado_vale_1():
    assert ap_at_k([1, 2, 3], {1, 2, 3}) == 1


def test_ap_sin_aciertos_vale_0():
    assert ap_at_k([4, 5, 6], {1, 2, 3}) == 0


def test_ap_sin_recomendaciones_vale_0():
    assert ap_at_k([], {1, 2}) == 0


def test_ap_caso_a_mano():
    # aciertos en las posiciones 1 y 3: (1/1 + 2/3) / min(2, 12) = 0,8333
    assert ap_at_k([1, 9, 3], {1, 3}) == pytest.approx(5 / 6)


def test_ap_mas_de_12_compras_divide_entre_12():
    # 12 aciertos de 20 compras: perfecto dentro de lo acertable → 1, no 12/20
    assert ap_at_k(list(range(12)), set(range(20))) == 1


def test_ap_solo_mira_los_k_primeros():
    # el acierto en la posición 13 no cuenta
    assert ap_at_k(list(range(100, 112)) + [1], {1}) == 0


def test_ap_repetidos_dan_error():
    with pytest.raises(ValueError):
        ap_at_k([1, 1, 1], {1})


def test_ap_repetido_fuera_del_top_k_no_da_error():
    assert ap_at_k(list(range(12)) + [0], {0}) == 1


def test_ap_sin_compras_da_error():
    with pytest.raises(ValueError):
        ap_at_k([1, 2], set())


# ---------- map_at_k: un corte ----------

@pytest.fixture
def respuesta():
    # cliente 10 compra {1, 2}; cliente 20 compra {3}
    return pd.DataFrame({"customer_idx": [10, 10, 20], "article_idx": [1, 2, 3]})


def test_map_oraculo_vale_1(respuesta):
    _, map_k = map_at_k(respuesta, {10: [1, 2], 20: [3]})
    assert map_k == 1


def test_map_sin_recomendaciones_vale_0(respuesta):
    _, map_k = map_at_k(respuesta, {})
    assert map_k == 0


def test_map_cliente_sin_recomendaciones_cuenta_como_0(respuesta):
    ap, map_k = map_at_k(respuesta, {10: [1, 2]})
    assert ap[20] == 0
    assert map_k == 0.5


def test_map_ignora_clientes_que_no_compran(respuesta):
    ap, _ = map_at_k(respuesta, {10: [1, 2], 20: [3], 99: [1]})
    assert set(ap.index) == {10, 20}
