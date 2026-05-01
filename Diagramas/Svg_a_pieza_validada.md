

## Diagrama - Flujo general: de SVG a pieza validada

```mermaid
flowchart TD
    A([Archivo SVG de entrada])
    B[Parseo XML<BR/> construcción del grafo]
    C[Clasificación de nodos<BR/>GNN · PyTorch Geometric]
    D[Estimación del espesor t*<BR/>moda histograma + consenso GNN]
    E{Estrategia<BR/>de adaptación}
    F[Estrategia A<BR/>Escalado global · S = t_real / t*]
    G[Estrategia B<BR/>Modificación localizada<BR/>solo nodos de uniones]
    H[SVG adaptado<BR/>+ compensación de kerf]
    I[Fabricación física<BR/>Corte láser · 3 réplicas<BR/>MDF / triplay 3–6 mm]
    J[Validación dimensional<BR/>calibrador digital · holgura 0–0.3 mm]
    K{Ensamble<BR/>exitoso}
    L([Métricas finales<BR/>F1 · MAE · tasa de ensamble])
    M([Análisis estadístico<BR/>t-Student · Mann-Whitney · Chi²])
    KERF([Kerf + espesor real])

    A --> B --> C --> D --> E
    E -->|A: global| F
    E -->|B: localizada| G
    F --> H
    G --> H
    KERF -->|input usuario| H
    H --> I --> J --> K
    K -->|sí| L
    K -->|no| M
    M --> L
```
