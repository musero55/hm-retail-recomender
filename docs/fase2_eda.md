# Fase 2 — Análisis exploratorio (EDA)

**Objetivo:** responder solo las preguntas que cambian una decisión del modelo (D-017) y fijar los límites dentro de los que trabajará la Fase 3.
**Datos:** `transactions_dev` (todo lo anterior a 2020-09-16, sin la semana de test), leída como `hm_analyst` (D-018). Agregaciones en SQL dentro de PostgreSQL; a pandas solo llegan resultados pequeños (D-016).
**Semanas:** de miércoles a martes, ancladas en el inicio del test (2020-09-16). Validación: 2020-09-09 → 2020-09-15.

| Notebook | Contenido |
|---|---|
| [`00_table_exploration`](../notebooks/00_table_exploration.ipynb) | Tablas, columnas, calidad de los datos (pregunta H) |
| [`01_eda_temporal`](../notebooks/01_eda_temporal.ipynb) | Series semanales, canal y COVID, estacionalidad, clientes nuevos (A y C) |
| [`02_eda_clientes`](../notebooks/02_eda_clientes.ipynb) | Frecuencia de compra, historial de los compradores de la validación, recompra (B, C y E) |

## Preguntas, respuestas y decisiones

| # | Pregunta | Respuesta | Decisión |
|---|---|---|---|
| **H** | Calidad: nulos, edades, precios extremos | Pocos nulos (~1 % en tres columnas de `customers`), 9,36 % de filas duplicadas (unidades de la misma compra), precios mínimos sospechosos, compras de cientos de unidades | No se borra nada: lo raro se neutraliza al calcular (D-020). La etiqueta y la popularidad cuentan artículos y clientes distintos, no unidades |
| **A** | Ventas y clientes por semana; COVID; estacionalidad | La forma del año se repite (rebajas de verano, finales de septiembre; el Black Friday se desfasa una semana). Cierre COVID 2020-03-25 → 04-29: 100 % online. La semana de validación es normal | Warm-up de un año: ningún corte antes del 2019-09-18, como mucho 51 cortes de entrenamiento (D-021). La ventana la elige la validación entre tres candidatas. Las semanas del cierre se mantienen (R-10) |
| **B** | Compras por cliente | El 34 % de los clientes compró en una sola semana, inflado por la censura por la derecha (quien llegó tarde no ha tenido tiempo de volver) | Por sí solo no mide el cold start: lo que importa es quién compra en la semana que se predice (C) |
| **C** | Compradores de la validación sin historial | Sin historial **7,5 %** · poco historial (1–4 semanas) **18,7 %** · historial amplio (5 o más) **73,8 %**. Entre los compradores de una semana dominan los frecuentes (sesgo por frecuencia) | Fallback por popularidad para el 7,5 %. El MAP@12 se reporta también por estos tres grupos (D-015). El ranker es la parte que más hay que cuidar: le llega el 92,5 % |
| **E** | Recompra del mismo artículo o del mismo producto | En 4 semanas de entrenamiento (2020-08-12 → 09-08): es recompra el **3,8 %** de los pares cliente–artículo por artículo, el **8,9 %** por producto (+5,0 puntos con solo los otros colores) y el **64,7 %** por tipo de producto (+55,8, pero el tipo engloba miles de artículos). De las recompras de artículo, el 36,5 % es de algo comprado la semana anterior, el 53,9 % en las últimas 4 y el 92,2 % en las últimas 52, sin un punto en el que la curva se estabilice | Candidatos de recompra a nivel de **producto**. Mirar **como mínimo 4 semanas** atrás; el número exacto se decide en la validación. La recencia entra como variable del ranker; el tipo de producto, como afinidad, no como candidato |

## Límites que el EDA fija para el modelo

- **Cortes:** del 2019-09-18 en adelante; el primer año solo aporta historial (D-021).
- **Validación representativa:** la semana del 2020-09-09 es normal (255 k unidades, 72 k clientes, 69 % online), parecida a la misma semana de 2019.
- **Ventanas candidatas:** últimas N semanas · últimas N semanas + las mismas de 2019 · todo desde el 2019-09-18.
- **Grupos del desglose del MAP@12:** 0 · 1–4 · 5 o más semanas con compra antes del corte (D-015).
- **Recompra:** nivel de producto, al menos 4 semanas atrás.
- **Popularidad:** contada por clientes distintos. Como el número de clientes activos varía mucho de una semana a otra, mejor como cuota o puesto dentro de la semana que como recuento bruto.

## Preguntas que pasan a otras fases

Ninguna hace falta para los baselines de la Fase 3, así que se responden donde se usan:

| # | Pregunta | Dónde y cómo |
|---|---|---|
| **D** | % de ventas de la validación de artículos sin ventas previas (cold start de artículos) | Fase 3: es el techo de cualquier recomendador que solo use el historial; se mide al evaluar. Fase 4: decide si hace falta una fuente de candidatos de novedades (R-09) |
| **F** | Parecido entre los top-12 de semanas seguidas; cuánto dura una moda | Fase 3: se prueba el baseline de popularidad con 1, 2 y 4 semanas y decide la validación |
| **G** | Concentración de las ventas en los artículos más vendidos | Fase 3: se mide sobre las recomendaciones, con la cobertura del catálogo (D-015) |

## Riesgos y supuestos que deja la fase

- **Censura por la derecha:** el 34 % de clientes de una sola semana está inflado. No se cuantifica porque no cambia ninguna decisión.
- **La recompra se midió en agosto–septiembre de 2020**, semanas normales. En rebajas o Black Friday puede ser distinta.
- **Censura por la izquierda:** mitigada con el warm-up (R-07).
- **Validación de una sola semana** (R-02), **compras en tienda sin identificar** (R-08), **semanas del cierre COVID** dentro del entrenamiento (R-10): siguen abiertos.

Detalle y decisiones completas: [ADR.md](ADR.md) · riesgos: [assumptions_and_risks.md](assumptions_and_risks.md).
