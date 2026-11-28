# Pacote Geoespacial Compartilhado (`geoespacial/`)

Centraliza os motores matemáticos puros (livres de dependências C/GDAL e de `PySide6`) e clientes HTTP resilientes usados tanto pelos scripts de banco/catálogo quanto pela aba `Navegação` do Editor Aresta:

| Módulo | Responsabilidade |
| :--- | :--- |
| `transporte_http_streaming.py` | Leitura HTTP em blocos de `64 KB` com descompressão em streaming (`zstd`, `br`, `gzip`, `deflate`), failover automático entre espelhos, progresso e cancelamento cooperativo. |
| `cliente_overpass.py` | Cliente unificado da Overpass API compartilhado entre a malha rodoviária regional (`4/60/150 km`) e a extração local de contexto vetorial do pico. |
| `extrator_contexto_osm.py` | Extração de hidrografia, massas d'água, rocha/mata, áreas protegidas e vias locais num envelope `+1,8 km` codificado em deltas `packed sint32` `E7`. |
| `cliente_terrarium.py` | Coleta de tiles PNG `256x256` em `zoom = 14` do `AWS Open Data Terrarium` (`SRTM 30m`) e interpolação bicúbica *Catmull-Rom*. |
| `extrator_curvas_nivel.py` | Extração de isolinhas suaves de `10m`/`50m` (*Marching Squares* + *Chaikin*) e cálculo bidirecional de duração e altimetria pela função de Tobler. |
| `deduplicador_gpx.py` | Deduplicação bidirecional de arquivos `.gpx`, eliminação de *auto-retracing*, costura em bifurcações e reconciliação de waypoints contra a malha unificada. |
| `validador_navegacao.py` | Auditoria topológica de conectividade direcionada desde `EstacionamentoPico` até cada `PontoDestinoEscalada` e detecção de conflitos de waypoints. |

Todos os clientes de fronteira possuem Fakes determinísticos em memória (`*_fake.py`) validados por suítes espelhadas 1:1 (`*_fake_test.py`).
