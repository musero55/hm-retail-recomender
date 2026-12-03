# Supuestos y riesgos — hm-retail-rec

Solo los supuestos y riesgos que **pueden cambiar las conclusiones** del proyecto. 🔴 = alto · 🟡 = medio.

| ID | Nivel | Supuesto / riesgo | Por qué puede cambiar la conclusión | Mitigación | Estado |
|---|---|---|---|---|---|
| R-01 | 🟡 | `customers` es una foto del final del periodo (`age`, `club_member_status`…), no del momento de cada compra | si se usan como variables, hay una fuga leve de información del futuro y las métricas salen algo optimistas | documentarlo; priorizar variables de comportamiento calculadas solo con datos anteriores al corte | Abierto |
| R-02 | 🟡 | La validación usa una sola semana (2020-09-09 → 09-15) | una semana atípica (promociones) puede elegir un modelo "ganador" que no generaliza | ampliar a backtesting con varias semanas (D-014) | Abierto |
| R-03 | 🟡 | `price` está normalizado y es el precio pagado por transacción; se supone la misma transformación para todos los precios | si no es así, las comparaciones de precio no valen; en ningún caso hay ROI en euros | usar el precio solo de forma relativa; declararlo como limitación | Abierto |
| R-04 | 🟡 | La métrica offline (MAP@12) mide aciertos, no ventas causadas por el recomendador (incrementalidad) | una mejora en MAP no garantiza más ventas reales | declarar la limitación y describir el diseño de un test A/B en el README | Abierto (limitación) |
| R-05 | 🟡 | La barrera del test (D-018) solo protege las conexiones como `hm_analyst`; `postgres` (extensión de VS Code, `role="admin"`) sí ve la semana de test | explorar como `postgres` contaminaría el test y la evaluación final dejaría de ser limpia | explorar siempre como `hm_analyst`; `admin` solo para la evaluación final | Abierto |
| R-06 | 🟡 | Tamaño desconocido del *cold start* (clientes y artículos sin historial) | si es alto, los modelos basados en historial rinden poco y cambia la elección de modelo y de fallback | cuantificarlo en el EDA (preguntas C y D) | Abierto |
| R-07 | 🟡 | Censura por la izquierda: los datos empiezan el 2018-09-20, así que las primeras cohortes mezclan clientes nuevos con clientes antiguos | retención inflada en las primeras cohortes → conclusión errónea sobre cuánto historial usar para entrenar | en el NB 01, ventana de observación de varios meses antes de etiquetar a un cliente como nuevo (y declarar que la reduce, no la elimina) | Abierto |
