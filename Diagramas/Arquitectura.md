## Diagrama 1 - Arquitectura del framework

```mermaid
flowchart TB
    ENTRADA([Archivo SVG de entrada<BR/>SVG 1.1 / 2.0 · paths bien formados])

    %% MÓDULO 1
    subgraph M1 [" "]
        M1_T["<b>Módulo 1 · Parser SVG</b><br/>constructor de grafo"]
        style M1_T fill:none,stroke:none
        M1A[Lectura de comandos d<br/>H · V · L · M · Z]
        M1B[Extracción de segmentos<br/>longitud · ángulo · orientación]
        M1C[Construcción del grafo G<br/>nodos · aristas por vecindad KNN]
        
        M1_T ~~~ M1A
        M1A --> M1B --> M1C
    end

    %% MÓDULO 2
    subgraph M2 [" "]
        M2_T["<b>Módulo 2 · Clasificación GNN</b>"]
        style M2_T fill:none,stroke:none
        M2A[Propagación de mensajes<BR/>message-passing por capas]
        M2B[Clasificación de nodos<BR/>finger_tab · finger_slot · finger_joint_edge<BR/>t_slot_wall · t_slot_base · free_edge]
        
        M2_T ~~~ M2A
        M2A --> M2B
    end

    %% MÓDULO 3
    subgraph M3 [" "]
        M3_T["<b>Módulo 3 · Estimación de espesor t*</b>"]
        style M3_T fill:none,stroke:none
        M3A[Moda del histograma<BR/>de longitudes · resolución 0.1 mm]
        M3B[Estimador de consenso<BR/>ponderado por probabilidades GNN]
        
        M3_T ~~~ M3A
        M3A --> M3B
    end

    %% MÓDULO 4
    subgraph M4 [" "]
        M4_T["<b>Módulo 4 · Adaptación geométrica</b>"]
        style M4_T fill:none,stroke:none
        M4A[Estrategia A<BR/>Escalado global · factor S = t_real / t*]
        M4B[Estrategia B<BR/>Modificación localizada de uniones]
        
        M4_T ~~~ M4A
    end

    KERF([Kerf + espesor real<BR/>Input del usuario])
    SALIDA([SVG adaptado + reporte JSON])

    %% Conexiones principales
    ENTRADA --> M1
    M1 --> M2
    M2 --> M3
    M2 --> M4
    M3 -->|t*| M4
    KERF -->|parámetro externo| M4
    M4 --> SALIDA
```

