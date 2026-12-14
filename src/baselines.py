"""
Baselines de la Fase 3: popularidad y recompra + popularidad (versiones A y B).

Todo lo que usan sale de t_dat < fecha_corte. Devuelven listas o diccionarios {customer_idx: lista de article_idx}
listos para src.evaluacion.map_at_k.

Elegidos en la Fase 3 (4 cortes de entrenamiento): popularidad W = 1; recompra + popularidad versión B, N = 8.
    from src.baselines import candidatos_popularidad, recompra_mas_popularidad_otro_color
    top_12 = candidatos_popularidad(VAL_START, w=1)
    recomendaciones = recompra_mas_popularidad_otro_color(VAL_START, ventana_recompra=8)
"""

from datetime import timedelta

from src.db.connection import read_sql
from src.evaluacion import dividir_respuestas


def candidatos_popularidad(fecha_corte, w, k=12):
    """
    Baseline 1: los k artículos comprados por más clientes distintos en las w semanas anteriores al corte.

    fecha_corte: Ventana = fecha_corte - 7·w ≤ t_dat < fecha_corte
    w:           tamaño de la ventana en semanas (W).
    k:           número de artículos que se devuelven (12 por defecto).
    Devuelve: lista de k article_idx, de más a menos clientes distintos. Si empatan, va primero
              el article_idx menor: el desempate es arbitrario, pero hace el resultado reproducible.
    """
    inicio = fecha_corte - timedelta(weeks=w)

    q = """
        SELECT
            article_idx,
            COUNT(DISTINCT customer_idx) AS n_clientes
        FROM transactions_dev
        WHERE t_dat < %(fecha_corte)s
        AND t_dat >= %(inicio)s
        GROUP BY article_idx
        -- Ordenamos con los k artículos más populares, desempatamos con el número de artículo
        ORDER BY n_clientes DESC, article_idx
        LIMIT %(k)s;
        """
    df_pop = read_sql(q, {"fecha_corte": fecha_corte, "inicio": inicio, "k": k})
    return df_pop["article_idx"].tolist()


def candidatos_recompra_articulos(fecha_corte, semanas_recompra, k=12) -> dict:
    """
    Candidatos de recompra (versión A): los artículos que cada cliente evaluado compró en las
    semanas_recompra semanas anteriores al corte, del comprado más recientemente al más antiguo.

    fecha_corte:      Ventana = fecha_corte - 7·semanas_recompra ≤ t_dat < fecha_corte (solo pasado).
    semanas_recompra: tamaño de la ventana de recompra en semanas (N).
    k:                máximo de artículos por cliente (12 por defecto).
    Devuelve: diccionario {customer_idx: lista de article_idx}. Solo están los clientes evaluados
              (los que compran en la semana del corte) con alguna compra en la ventana.
              Empates de fecha: primero el article_idx menor, para que sea reproducible.
    """
    inicio = fecha_corte - timedelta(weeks=semanas_recompra)     # Semanas para evaluar la recompra
    q = """
        WITH compradores AS (                              -- clientes evaluados desde la semana de corte
            SELECT DISTINCT customer_idx
            FROM transactions_dev
            WHERE t_dat >= %(fecha_corte)s AND t_dat < %(fecha_corte)s + 7
        ),
        historial AS (                                     -- cada par cliente-artículo, con su última fecha de compra del artículo
            SELECT customer_idx, article_idx, MAX(t_dat) AS ultima_compra
            FROM transactions_dev
            WHERE t_dat >= %(inicio)s AND t_dat < %(fecha_corte)s
            AND customer_idx IN (SELECT customer_idx FROM compradores)
            GROUP BY customer_idx, article_idx
        ),
        numerados AS (                                     -- para cada cliente, su lista de artículos comprados recientemente
            SELECT *, ROW_NUMBER() OVER (PARTITION BY customer_idx ORDER BY ultima_compra DESC, article_idx) AS pos
            FROM historial
        )
        SELECT customer_idx, article_idx, pos
        FROM numerados
        WHERE pos <= %(k)s
    """
    df_recompra_articulo = read_sql(q, {"fecha_corte": fecha_corte, "inicio": inicio, "k": k})

    # Diccionario con el cliente y su lista de candidatos
    return (df_recompra_articulo
            .sort_values(["customer_idx", "pos"])   # Ordenamos por cliente y posición de artículo
            .groupby(by="customer_idx")["article_idx"]
            .agg(list)
            .to_dict())


def recompra_mas_popularidad_articulos(fecha_corte, ventana_recompra, ventana_popularidad=1, k=12) -> dict:
    """
    Baseline 2, versión A: para cada cliente evaluado, sus candidatos de recompra por artículo
    y, detrás, los artículos populares que no estén ya en la lista, hasta k.

    fecha_corte:         corte (miércoles); clientes evaluados = los que compran en su semana.
    ventana_recompra:    semanas de recompra (N).
    ventana_popularidad: semanas de popularidad para el relleno (W = 1, elegida en el baseline 1).
    k:                   longitud de la lista (12 por defecto).
    Devuelve: diccionario {customer_idx: lista de k article_idx sin repetidos} con TODOS los clientes
              evaluados; quien no tiene candidatos de recompra recibe la lista de popularidad.
    """
    clientes = dividir_respuestas(fecha_corte).customer_idx.unique()            # Clientes únicos evaluados
    candidatos_r = candidatos_recompra_articulos(fecha_corte, ventana_recompra)    # Candidatos por recompra
    candidatos_p = candidatos_popularidad(fecha_corte, ventana_popularidad, k)     # Candidatos de popularidad

    recomendaciones = {}
    for c in clientes:
        propios_recompra = candidatos_r.get(c, [])                                   # Sin recompra: lista vacía
        relleno_popular = [a for a in candidatos_p if a not in propios_recompra]     # Populares que no están en recompra
        recomendaciones[c] = (propios_recompra + relleno_popular)[:k]                # Unimos y nos quedamos con k
    return recomendaciones


def candidatos_otro_color(fecha_corte, semanas_recompra, k=12) -> dict:
    """
    Candidatos de recompra por producto (versión B): para cada producto que el cliente compró en
    las semanas_recompra semanas anteriores al corte, el otro color (artículo del mismo product_code)
    que más clientes distintos compraron la semana anterior al corte.

    fecha_corte:      Ventana de recompra = fecha_corte - 7·semanas_recompra ≤ t_dat < fecha_corte;
                      popularidad del color = fecha_corte - 7 ≤ t_dat < fecha_corte.
    semanas_recompra: tamaño de la ventana de recompra en semanas (N).
    k:                máximo de artículos por cliente (12 por defecto).
    Devuelve: diccionario {customer_idx: lista de article_idx}, un color por producto, ordenados por la
              última compra del producto. Excluye los artículos que el cliente ya compró en la ventana y
              los colores sin ventas la semana anterior (que además asegura que existían antes del corte).
    """
    inicio = fecha_corte - timedelta(weeks=semanas_recompra)
    q = """
        WITH compradores AS (            -- clientes evaluados (compran en la semana del corte)
            SELECT DISTINCT customer_idx
            FROM transactions_dev
            WHERE t_dat >= %(fecha_corte)s AND t_dat < %(fecha_corte)s + 7
        ),
        comprados AS (                   -- artículos que cada cliente compró en la ventana (para no repetirlos)
            SELECT DISTINCT customer_idx, article_idx
            FROM transactions_dev
            WHERE t_dat >= %(inicio)s AND t_dat < %(fecha_corte)s
              AND customer_idx IN (SELECT customer_idx FROM compradores)
        ),
        productos AS (                   -- productos que compró cada cliente, con su última fecha de compra
            SELECT c.customer_idx, a.product_code, MAX(t.t_dat) AS ultima_compra
            FROM transactions_dev t
            JOIN articles a USING (article_idx)
            JOIN comprados c ON c.customer_idx = t.customer_idx AND c.article_idx = t.article_idx
            WHERE t.t_dat >= %(inicio)s AND t.t_dat < %(fecha_corte)s
            GROUP BY c.customer_idx, a.product_code
        ),
        ventas_semana AS (               -- clientes distintos por artículo en la semana anterior al corte
            SELECT t.article_idx, a.product_code, COUNT(DISTINCT t.customer_idx) AS n_clientes
            FROM transactions_dev t
            JOIN articles a USING (article_idx)
            WHERE t.t_dat >= %(fecha_corte)s - 7 AND t.t_dat < %(fecha_corte)s
            GROUP BY t.article_idx, a.product_code
        ),
        otros_colores AS (               -- colores del mismo producto que el cliente no compró, del más vendido al menos
            SELECT p.customer_idx, p.ultima_compra, v.article_idx,
                   ROW_NUMBER() OVER (PARTITION BY p.customer_idx, p.product_code
                                      ORDER BY v.n_clientes DESC, v.article_idx) AS rk
            FROM productos p
            JOIN ventas_semana v USING (product_code)
            WHERE NOT EXISTS (SELECT 1 FROM comprados c
                              WHERE c.customer_idx = p.customer_idx AND c.article_idx = v.article_idx)
        ),
        numerados AS (                   -- uno por producto (rk = 1), ordenados por la última compra del producto
            SELECT customer_idx, article_idx,
                   ROW_NUMBER() OVER (PARTITION BY customer_idx ORDER BY ultima_compra DESC, article_idx) AS pos
            FROM otros_colores
            WHERE rk = 1
        )
        SELECT customer_idx, article_idx, pos
        FROM numerados
        WHERE pos <= %(k)s
    """
    df = read_sql(q, {"fecha_corte": fecha_corte, "inicio": inicio, "k": k})
    return (df.sort_values(["customer_idx", "pos"])
              .groupby("customer_idx")["article_idx"]
              .agg(list)
              .to_dict())


def recompra_mas_popularidad_otro_color(fecha_corte, ventana_recompra, ventana_popularidad=1, k=12) -> dict:
    """
    Baseline 2, versión B (la elegida): para cada cliente evaluado, sus candidatos de recompra por artículo,
    después otro color de los productos que compró y, al final, populares hasta k.

    fecha_corte:         corte (miércoles); clientes evaluados = los que compran en su semana.
    ventana_recompra:    semanas de recompra (N), la misma para artículos y productos.
    ventana_popularidad: semanas de popularidad para el relleno (W = 1).
    k:                   longitud de la lista (12 por defecto).
    Devuelve: diccionario {customer_idx: lista de k article_idx sin repetidos} con TODOS los clientes
              evaluados, en el orden: propios → otros colores → populares.
    """
    clientes = dividir_respuestas(fecha_corte).customer_idx.unique()                   # Clientes evaluados del corte
    candidatos_r = candidatos_recompra_articulos(fecha_corte, ventana_recompra, k)     # Sus propios artículos (versión A)
    candidatos_color = candidatos_otro_color(fecha_corte, ventana_recompra, k)         # Otro color de cada producto que compró
    candidatos_p = candidatos_popularidad(fecha_corte, ventana_popularidad, k)         # Populares para rellenar

    recomendaciones = {}
    for c in clientes:
        propios = candidatos_r.get(c, [])                                              # Sin recompra: lista vacía
        colores = [a for a in candidatos_color.get(c, []) if a not in propios]         # Otros colores, sin repetir los propios
        relleno = [a for a in candidatos_p if a not in propios + colores]              # Populares que aún no están
        recomendaciones[c] = (propios + colores + relleno)[:k]                         # Por orden, y nos quedamos con k
    return recomendaciones
