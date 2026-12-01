# Decisao: fila diaria do feminino

Data: 2026-08-13

## Contexto

O grupo `feminino` recebe ofertas em 14 execucoes entre `08h` e `21h`. Antes
desta decisao, cada execucao do n8n buscava os elegiveis do momento. Nao havia
uma grade diaria persistida, nem garantia semanal de cobertura dos subnichos.

## Decisao

A inteligencia de selecao fica antes do n8n. O mesmo cron que executa o refresh
diario chama o planejador somente depois que a rechecagem termina. O planejador
le `offers.v_offer_ranking_current`, filtra `refresh_status='FRESH'`, aplica a
politica versionada e grava os slots em `offers.daily_dispatch_plan`, incluindo
o snapshot completo usado no envio: titulo, imagem, preco, avaliacao, vendas,
score, ranks, freshness e `latest_snapshot_id`. As views
`offers.v_daily_dispatch_ready*` sao apenas projecoes leves dessa fila; elas nao
recalculam o ranking.

A distribuicao fecha em:

- 124 slots fixos por dia;
- 16 slots rotativos por dia;
- 112 slots rotativos por semana;
- 14 janelas de 10 itens;
- cobertura semanal dos 31 subnichos;
- limite de 2 itens do mesmo subnicho por janela.

## Responsabilidades

O planejador decide score, cotas, rotacao, fallback, diversidade e sequencia.
O n8n consulta a janela corrente, monta a copy, envia para a allowlist e grava
`offers.publication_events`.

Se uma cota nao tiver candidatos `FRESH` suficientes, o planejador tenta
redistribuir dentro da mesma classe. Se ainda faltar slot, ele completa pelo
melhor score geral `FRESH` ainda nao usado, registrando
`selection_reason = <bucket>:top_score_fallback`. O planejador so falha quando
nao houver 140 candidatos `FRESH` suficientes no total para persistir um dia
completo.

Antes do envio, a consulta do n8n filtra e reserva diretamente os slots
persistidos com `FOR UPDATE SKIP LOCKED`. Ela exige status `planned`, tracking
pronto, quatro Sub IDs, short link, payload completo e snapshot `FRESH` do dia
planejado. Assim, duas execucoes concorrentes nao recebem a mesma oferta e o
claim nao expande as views de ranking. Cada evento referencia `dispatch_plan_id`;
um trigger sincroniza o estado final como `confirmed`, `failed` ou
`cancelled`, e o indice unico impede que a mesma oferta planejada gere dois
eventos.

Em `dry_run`, a mesma tabela e consultada sem `UPDATE`, claim ou vinculo de
`dispatch_plan_id`, preservando a fila real.

Planos criados antes da migration do payload persistido nao sao preenchidos
automaticamente: a recomputacao implicaria exatamente o caminho pesado que foi
removido do horario de envio. O rollout deve aplicar a migration e gerar um
novo plano antes de publicar o workflow novo. Um dia parcialmente consumido
exige reconciliacao explicita dos slots; nao deve ser apagado nem reaberto em
bloco.

## Operacao

O caminho operacional normal e unico e sequencial:

```text
shopee-refresh-plan-tracking.timer (06:30 BRT)
  -> refresh/rechecagem Shopee
  -> confirmacao automatica de no_node, quando habilitada
  -> planejamento e persistencia dos 140 slots do dia
  -> geracao dos links de tracking Shopee
  -> n8n consome 14 janelas de 10 itens entre 08:00 e 21:00 BRT
```

O wrapper `scripts/ops/run_shopee_refresh_plan_tracking.sh` mantem o lock durante
toda a cadeia. Qualquer falha interrompe as etapas seguintes e faz o service
terminar com erro. Nao existe um segundo cron para o planejador.

Os comandos abaixo ficam reservados para diagnostico ou recuperacao manual.
Gerar em modo somente leitura:

```powershell
.\.venv\Scripts\python.exe -m ofertas_bot.tools.plan_daily_dispatch --profile feminino
```

Persistir manualmente depois de conferir que o plano tem 140 itens:

```powershell
.\.venv\Scripts\python.exe -m ofertas_bot.tools.plan_daily_dispatch --profile feminino --apply
```

Um plano pode ser regenerado enquanto todos os seus slots estiverem em
`planned`. Depois que o consumo comecar, a substituicao do dia e bloqueada.
Slots planejados podem permanecer armazenados para auditoria mesmo quando
ficarem stale, mas deixam de aparecer como prontos para claim.

## Atualizacao 2026-11-30: bloco natalino

O profile `feminino` passou a reservar um bloco suplementar `natalino`, sem
alterar as quotas do bloco existente. A fila agora fecha em 238 itens por dia:
140 legados (10 por janela) mais 98 natalinos (7 por janela), nas mesmas 14
janelas de 08h a 21h. O sender n8n usa `limit=17`.

Os itens natalinos entram somente por `selection_mode=user_defined` e `itemId`,
com `selection_bucket='natalino_fixed'`. A matriz de `productCatId` continua
reservada ao bloco base. O planner exige 98 candidatos natalinos `FRESH` e
falha sem fallback se a base valida nao atingir 392 itens unicos para quatro
dias de cooldown. A incorporacao local e o gate de campos estao em
`scripts/shopee/prepare_natalino_catalog.py`; importacao Supabase e deploy nao
fazem parte desta execucao.
