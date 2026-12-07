# moai-flow-tokens

Cache de tokens del CDN de Flow (Argentina) para el plugin Moai AR.

Los tokens se generan pidiendo el seed de Flow a un redirector argentino a través
de proxies residenciales de Argentina, y se validan reproduciendo el MPD y el
segmento de inicialización. Duran 48 h y se refrescan cada 6 h.

El token **no está atado a la IP** de quien lo generó: cualquier IP que pueda
hablar con el CDN lo usa (verificado con MPD + init desde otra red).

- `tokens.json`: lista de tokens vigentes (+ `exp`).
- `tools/mint.py`: generador.
