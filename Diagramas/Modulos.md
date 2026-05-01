## Diagrama 3 - Entradas, procesos y salidas por módulo

```mermaid
flowchart LR
    subgraph ENT [Entradas]
        E1[SVG · comandos d\nH · V · L · M · Z]
        E2[Grafo G\natributos de nodos]
        E3[Grafo G + probabilidades GNN]
        E4[SVG · etiquetas · t*\nespesor real · kerf]
    end

    subgraph MOD [Módulos]
        M1[M1 · Parser SVG\nsegmentos · atributos geométricos]
        M2[M2 · Clasificación GNN\nmessage-passing · ventana 5 seg.]
        M3[M3 · Estimación t*\nmoda + consenso ponderado]
        M4[M4 · Adaptación\nEscalado global A · Modificación local B]
    end

    subgraph SAL [Salidas]
        S1[Grafo G · nodos · aristas\nJSON estructurado]
        S2[Etiquetas por nodo · 6 clases\nprobabilidades]
        S3[t* · intervalo de confianza\nerror vs. nominal]
        S4[SVG adaptado · reporte JSON\ncoords. orig. vs. mod.]
    end

    E1 --> M1 --> S1
    E2 --> M2 --> S2
    E3 --> M3 --> S3
    E4 --> M4 --> S4
```
