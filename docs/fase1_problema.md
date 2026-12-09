# Fase 1 · Problema de negocio, validación y plan de EDA

> Estado: ✅ cerrada (2026-12-02). Las decisiones detalladas están en [ADR.md](ADR.md) (D-013 a D-017).

## 1. Problema de negocio
H&M tiene **105.542 artículos** y **1,37 M de clientes**. Cada cliente solo ve una parte mínima del catálogo, y lo que no se le muestra no se vende.

> **Objetivo:** para cada cliente, recomendar **12 artículos** con la mayor probabilidad de que los **compre en los 7 días siguientes**.

- **Uso:** una selección personalizada semanal (por ejemplo, un email a los suscritos a *Fashion News*, ~35 % de los clientes, o una sección "Para ti" en la app para todos). El mismo modelo sirve para ambos canales.
- **Por qué 7 días y 12 artículos:** la moda cambia rápido; 12 artículos caben en un email o carrusel; es la formulación de la competición de Kaggle (permite compararse con una referencia pública).

## 2. Formulación
- **Feedback implícito:** solo hay compras (no valoraciones ni clics). "No compró" ≠ "no le gusta": probablemente no lo vio.
- **Tipo de problema:** *ranking*, una lista ordenada de 12 artículos por cliente.
- **Acierto:** un artículo de la lista que el cliente compró en esa semana. Se cuentan artículos distintos.

## 3. Validación temporal
```
 ──────────── entrenamiento ────────────┬── validación ──┬──── test ────┐
 2018-09-20  …………………………  2020-09-08   │ 09-09 → 09-15  │ 09-16 → 09-22 │
                                        │ (comparar)     │ (1 vez, al final)
```
- Semanas de **miércoles a martes**, alineadas con el último día del dataset (martes 2020-09-22): todas son de 7 días y **no se pierde ningún dato**.
- Para el test final se reentrena con todo ≤ 2020-09-15.
- **1 semana de validación** para empezar; el código se escribe como `evaluar(fecha_corte)` para ampliar a **backtesting** (varias semanas).
- **Nunca un split aleatorio** (ni k-fold): el modelo aprendería del futuro.

## 4. Métricas
| Métrica | Qué mide |
|---|---|
| **MAP@12** (principal) | aciertos y su posición en la lista |
| Recall@12 | qué parte de lo comprado aparece en los 12 |
| HitRate@12 | % de clientes con al menos un acierto |
| Cobertura | % del catálogo que llega a recomendarse |

Lo que importa es la **mejora sobre el baseline**, no el valor absoluto (será bajo). Solo se evalúa a los clientes que compran en la semana.

## 5. Trampas identificadas y cómo se abordan
| Trampa | Cómo se aborda |
|---|---|
| **Leakage temporal** | split por fechas; toda variable (popularidad, RFM, precio…) se calcula **solo con datos anteriores al corte** |
| **Mirar el test** | el EDA excluye la semana 2020-09-16 → 09-22 |
| **`customers.csv` es una foto final** | fuga leve; se documenta como limitación |
| **Cold start** (clientes y artículos sin historial) | se cuantifica en el EDA; fallback por popularidad |
| **Sesgo de popularidad** | cobertura junto a MAP; comparar contra baseline de popularidad |
| **Una semana atípica** (rebajas) | ampliar a backtesting más adelante |
| **Significativo ≠ importante** | con 1,37 M de clientes, mirar el tamaño del efecto (intervalos por bootstrap en la fase de evaluación) |

## 6. Limitaciones (para el README)
- `price` está normalizado y es el **precio pagado por transacción**: no hay euros, márgenes ni precio de catálogo → no se puede calcular el ROI real.
- **Métrica offline ≠ impacto real:** acertar no implica *causar* la venta (incrementalidad). Medirlo exigiría un test A/B en producción (grupo de control sin recomendaciones vs. grupo de test).

## 7. Plan de EDA (Fase 2)
Cada pregunta alimenta una decisión (D-017). Todo con datos **anteriores a 2020-09-16**.

| # | Pregunta | Decisión que alimenta |
|---|---|---|
| A | Ventas y clientes activos por semana; estacionalidad; efecto COVID (canal online vs. tienda) | cuánto historial usar para entrenar |
| B | Distribución de compras por cliente; % que compra una sola vez | tamaño del cold start de clientes |
| C | En la semana de validación, % de compradores sin compras previas | fallback para clientes nuevos |
| D | En la semana de validación, % de ventas de artículos sin ventas previas | cold start de artículos |
| E | Recompra: mismo artículo o mismo producto en otro color | fuerza del baseline "lo que ya compraste" |
| F | Parecido entre los top-12 de semanas consecutivas; cuánto dura un artículo "de moda" | baseline de popularidad, peso de lo reciente |
| G | Concentración: % de ventas del 1 % de artículos más vendidos | sesgo de popularidad, cobertura |
| H | Calidad: nulos, edades, precios extremos | limpieza |

**Herramientas:** agregaciones en **SQL dentro de PostgreSQL** (no se bajan 31 M de filas) → resultados en **pandas + gráficos** en `notebooks/` (D-016).

## Aplazado (D-017)
Valor relativo de los aciertos · precio estimado por artículo · RFM (entra en EDA y análisis de errores) · modelo de propensión a comprar · intervalos de confianza por bootstrap · segmentación de clientes por clustering (v2: como variable del ranker, solo si mejora el MAP@12, o para agrupar errores) · web del proyecto en GitHub Pages para la fase final (problema → datos → hallazgos del EDA → modelo → resultados → limitaciones, con los diagramas explicativos; candidato: Quarto, que genera la web a partir de notebooks y Markdown).
