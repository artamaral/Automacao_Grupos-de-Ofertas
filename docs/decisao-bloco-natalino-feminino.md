# Decisao: bloco natalino no profile feminino

Data: 2026-11-30

## Escopo

O catalogo natalino permanece dentro do profile `feminino`, em um unico
subniche operacional `natalino`. Nao ha novo profile, destino, workflow ou
matriz de `productCatId`.

O bloco feminino existente continua com 140 itens por dia: 10 itens em cada
uma das janelas de 08:00 a 21:00. O bloco suplementar adiciona 7 itens em cada
janela, totalizando 98 itens natalinos por dia e 238 itens planejados por dia.
O n8n apenas consome os 17 slots persistidos; ele nao escolhe nem expande o
ranking.

## Incorporacao do catalogo

Os itens natalinos ainda nao fazem parte do catalogo operacional. A ferramenta
`scripts/shopee/prepare_natalino_catalog.py` prepara o feed em duas fases:

1. deduplica por `itemId`, aplica evidencias natalinas e remove falsos positivos
   como `Natalia`, `Nataly`, `Natalie`, `Nathalia` e itens esportivos;
2. `scripts/shopee/enrich_natalino_catalog.py` consulta exatamente
   `productOfferV2(itemId)` em modo explicitamente autorizado e grava o
   resultado local;
3. cruza o resultado com o enriquecimento e so gera
   `natalino_catalog_ready.csv` quando titulo, links, imagem, preco, vendas,
   avaliacao e comissao estiverem presentes.

O resultado operacional usa `selection_mode=user_defined`,
`primary_subniche=natalino`, `selection_bucket=natalino_fixed` e
`selection_reason=user_defined:natalino_fixed`. O feed nao e usado para
inventar `productCatId`.

O gate exige 392 itens unicos e validos: 98 por dia vezes quatro dias de
cooldown. Se a base nao atingir o minimo, a etapa falha fechado, sem relaxar
avaliacao/comissao, sem duplicar item e sem usar fallback do bloco feminino.

## Planejamento e refresh

O refresh reserva 238 candidatos, mantendo as 78 vagas da matriz atual e as 62
vagas user-defined legadas no bloco base. As 98 vagas adicionais sao buscadas
exclusivamente entre itens `user_defined` do subniche `natalino`.

O planejador persiste 17 slots por hora: slots 1 a 10 do bloco existente e
slots 11 a 17 do bloco natalino. A fila natalina exige `refresh_status='FRESH'`
e nao aceita fallback para item comum, `STALE` ou origem `productCatId`.

## Validacao

Devem ser validados localmente antes de qualquer aplicacao remota:

- taxonomia com `natalino` e exclusoes de identidade;
- 392 itens validos, unicos por `itemId`;
- 98 itens natalinos no dia;
- 7 itens natalinos em cada uma das 14 janelas;
- 140 itens legados preservados;
- 238 linhas totais e `slot_sequence` de 1 a 17;
- ausencia de fallback natalino e bloqueio quando houver `STALE` ou shortage;
- n8n com `limit=17`, mesma allowlist e mesmo destino feminino.

Esta mudanca nao executa importacao no Supabase, deploy do n8n ou envio real.
Essas etapas dependem da validacao local do usuario e de credenciais/ambiente
externo.
