"""
Evaluación de un corte (Fase 3): respuesta, grupo de historial, AP@k / MAP@k y techo por artículos nuevos.

Un corte es un miércoles (fecha_corte): lo que usa el recomendador sale de t_dat < fecha_corte;
la respuesta, de la semana fecha_corte ≤ t_dat < fecha_corte + 7.

Uso:
    from src.evaluacion import dividir_respuestas, map_at_k
    respuesta = dividir_respuestas(VAL_START)
    ap_por_cliente, map_12 = map_at_k(respuesta, recomendaciones)
"""

import numpy as np
import pandas as pd

from src.db.connection import read_sql


def dividir_respuestas(fecha_corte):
    """
    Respuesta de un corte: lo que compra cada cliente en la semana que empieza en fecha_corte.

    fecha_corte: Semana = fecha_corte ≤ t_dat < fecha_corte + 7.

    Devuelve: DataFrame con un par (customer_idx, article_idx) por fila, sin repetidos
              (varias unidades del mismo artículo cuentan una vez).
    """
    q = """
    SELECT DISTINCT
        customer_idx,
        article_idx
    FROM transactions_dev
    WHERE t_dat >= %(fecha_corte)s
    AND t_dat < %(fecha_corte)s + 7
    """
    return read_sql(q, {"fecha_corte": fecha_corte})


def obtener_grupo_historial(fecha_corte):
    """
    Grupo de historial de los clientes evaluados en un corte (los que compran en la semana que empieza en fecha_corte).

    fecha_corte: miércoles (date). Historial = semanas distintas con compra antes del corte (t_dat < fecha_corte),
                 desde el inicio de los datos.
    Devuelve: DataFrame con una fila por cliente evaluado:
              customer_idx · semanas_previas (0 si no compró antes) · grupo ("0", "1-4", "5+"; categoría ordenada).
    """
    q = """
    WITH compradores AS (
        -- Clientes que compraron en la semana de corte
        SELECT DISTINCT customer_idx
        FROM transactions_dev
        WHERE t_dat >= %(fecha_corte)s
        AND t_dat < %(fecha_corte)s + 7
    ),
    historico AS (
        -- Para cada cliente obtenido, contamos cuántas semanas distintas compró
        SELECT
            customer_idx,
            COUNT(DISTINCT (FLOOR((t_dat - %(fecha_corte)s) / 7.0)::INT)) AS semanas_previas
        FROM transactions_dev
        WHERE t_dat < %(fecha_corte)s
        AND customer_idx IN (SELECT customer_idx FROM compradores)
        GROUP BY customer_idx
    )
    SELECT
        customer_idx,
        COALESCE(h.semanas_previas, 0) AS semanas_previas
    FROM compradores AS c
    LEFT JOIN historico AS h USING (customer_idx);
    """
    df_historico = read_sql(q, {"fecha_corte": fecha_corte})
    df_historico["grupo"] = pd.cut(df_historico["semanas_previas"], bins=[-1, 0, 4, np.inf], labels=["0", "1-4", "5+"])
    return df_historico


def ap_at_k(recomendados: list, comprados: set, k=12):
    """
    AP@k (Average Precision) de un cliente: premia acertar y acertar arriba.

    recomendados: lista ordenada de artículos (la posición 1 es la primera); solo se miran los k primeros.
                  Lista vacía = cliente sin recomendaciones → AP 0.
    comprados:    set de artículos distintos que compró el cliente en la semana del corte (su respuesta).
    k:            número de posiciones evaluadas (12 por defecto).
    Devuelve: float entre 0 y 1 = suma de P(posición) en cada acierto / min(len(comprados), k),
              donde P(posición) = aciertos hasta esa posición / posición.
    Lanza ValueError si comprados está vacío (un cliente evaluado siempre ha comprado algo)
    o si hay artículos repetidos en los k primeros recomendados (fallo del baseline: cada uno contaría como acierto).
    """
    # Cogemos los k primeros elementos de la lista de recomendados
    top_k = recomendados[:k]

    if not comprados:
        raise ValueError("Comprados esta vacio")
    if len(set(top_k)) != len(top_k):
        raise ValueError("Duplicados en el baseline")

    num_aciertos = 0
    suma_precisiones = 0

    # Asignamos la posición a los top_k artículos con enumerate desde 1
    for posicion, articulo in enumerate(top_k, start=1):
        # Si el artículo está en comprados, sumamos un acierto y su precisión (aciertos hasta aquí / posición)
        if articulo in comprados:
            num_aciertos += 1
            suma_precisiones += num_aciertos / posicion

    # Se divide entre los aciertos posibles: si el cliente compra más de 12 artículos, como mucho se aciertan 12.
    # Si el recomendador acierta 12 pero el cliente compra 20, dividir entre 20 infravaloraría la métrica.
    return suma_precisiones / min(len(comprados), k)


def map_at_k(respuesta_corte: pd.DataFrame, recomendaciones: dict, k=12):
    """
    MAP@k de un corte: media de los AP@k de todos los clientes evaluados (los que compran en la semana del corte).

    respuesta_corte: DataFrame de pares (customer_idx, article_idx), tal como lo devuelve dividir_respuestas.
    recomendaciones: diccionario {customer_idx: lista ordenada de artículos}. Un cliente evaluado que no esté
                     cuenta con lista vacía (AP 0); los clientes recomendados que no compran se ignoran.
    k:               número de posiciones evaluadas (12 por defecto).
    Devuelve: tupla (ap_por_cliente, map_k)
              · ap_por_cliente: Series con índice customer_idx y el AP de cada cliente evaluado (name="ap"),
                para el desglose por grupo de historial.
              · map_k: float, el MAP@k (media de ap_por_cliente).
    """
    ap_clientes = []

    # Agrupamos por cliente, agregamos en un set de artículos únicos y lo pasamos a un diccionario para el bucle
    par_cliente_articulo_dict = (respuesta_corte
                                 .groupby("customer_idx", as_index=True)["article_idx"]
                                 .agg(set)
                                 ).to_dict()

    # Para cada cliente evaluado, su average precision (ap) con sus recomendaciones (o ninguna)
    for cliente, articulos_comprados in par_cliente_articulo_dict.items():
        ap = ap_at_k(recomendaciones.get(cliente, []), articulos_comprados, k)
        ap_clientes.append((cliente, ap))

    ap_por_cliente = pd.Series(dict(ap_clientes), name="ap")
    map_k = ap_por_cliente.mean()
    return (ap_por_cliente, map_k)


def techo_recomendacion(fecha_corte):
    """
    Diagnóstico de un corte: qué parte de la respuesta se puede acertar con el historial.

    fecha_corte: respuesta = fecha_corte ≤ t_dat < fecha_corte + 7; pasado = t_dat < fecha_corte.

    Devuelve: DataFrame de una fila con
        pares            pares cliente–artículo de la respuesta (los de dividir_respuestas)
        pares_nuevos     pares cuyo artículo no tiene ninguna venta antes del corte (inalcanzables)
        pares_recientes  pares cuyo artículo tuvo su primera venta en [fecha_corte − 7, fecha_corte)
    """
    q = """
    WITH primera_venta AS (       -- una fila por artículo: su primera venta antes del corte
        SELECT
            article_idx,
            MIN(t_dat) AS primera_fecha
        FROM transactions_dev
        WHERE t_dat < %(fecha_corte)s
        GROUP BY article_idx
    ),
    respuestas AS (               -- pares cliente–artículo de la semana del corte
        SELECT DISTINCT
            customer_idx,
            article_idx
        FROM transactions_dev
        WHERE t_dat >= %(fecha_corte)s
        AND t_dat < %(fecha_corte)s + 7
    )
    SELECT
        COUNT(*)                                                      AS pares,
        COUNT(*) FILTER (WHERE primera_fecha IS NULL)                 AS pares_nuevos,
        COUNT(*) FILTER (WHERE primera_fecha >= %(fecha_corte)s - 7)  AS pares_recientes
    FROM respuestas
    LEFT JOIN primera_venta USING (article_idx)   -- LEFT JOIN: se conservan todos los pares de la respuesta
    """
    return read_sql(q, {"fecha_corte": fecha_corte})
