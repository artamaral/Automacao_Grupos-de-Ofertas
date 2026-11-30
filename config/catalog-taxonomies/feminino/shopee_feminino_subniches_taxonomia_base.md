# Taxonomia base — Shopee Feminino

Arquivo oficial para classificação de `subniches` no `catalog_cleaning_harness_v2.py`.

## Regra operacional

- A versao `feminino_v2_20261130` inclui explicitamente o subniche operacional `natalino` para o bloco suplementar de Natal.

- Não criar novos subniches durante a execução da limpeza.
- Novas palavras-chave podem ser associadas somente aos subniches já listados em `allowed_subniches`.
- Se uma palavra-chave não existir no arquivo-base, registrar em `unmapped_source_keywords` e revisar a taxonomia antes da próxima execução.
- `productName` deve ser usado apenas pelas regras de fallback quando `source_hits` estiver vazio ou genérico.

## Termos proibidos

Remover ofertas do perfil `feminino` quando os campos textuais indicarem itens masculinos, produtos pet, roupas para criancas ou adolescentes, itens de gestacao/maternidade ou sinais claros de mae e bebe:

- `masculino`
- `masculina`
- `masculinos`
- `masculinas`
- `cueca`
- `cachorro`
- `cachorros`
- `cães`
- `caes`
- `canino`
- `felino`
- `roupa pet`
- `para cachorro`
- `coleira pet`
- `peitoral pet`
- `petshop`
- `parto`
- `partos`
- `gestante`
- `gestacao`
- `gestação`
- `bebe`
- `bebê`
- `bebes`
- `bebês`
- `infantil`
- `infantis`
- `juvenil`
- `juvenis`
- `menino`
- `maternidade`
- `materno`
- `materna`
- `maternal`

## Resumo

- Perfil: `feminino` / `Feminino`
- Linhas analisadas: `176101`
- Subnichos permitidos: `37`
- Palavras-chave mapeadas: `148`

## Subnichos e palavras-chave

### `acessorios-femininos`

- `óculos feminino`

### `bolsas-e-carteiras`

- `bolsa feminina`
- `carteira feminina`

### `calcados-chinelo`

- `chinelo`
- `chinelo feminino`

### `calcados-mocassim`

- `loafer feminino`
- `mocassim`
- `mocassim feminino`

### `calcados-rasteirinha`

- `rasteira`
- `rasteira feminina`
- `rasteirinha`

### `calcados-sandalia`

- `papete`
- `sandal`
- `sandalia`
- `sandalia feminina`
- `sandália`
- `sandália feminina`

- `tamanco`

### `calcados-sapatilha`

- `sapatilha`
- `sapatilha feminina`

### `cabelo-ferramentas`

- `babyliss`
- `chapinha`
- `escova secadora`
- `modelador de cabelo`
- `secador cabelo`

### `cabelo-tratamento`

- `creme cabelo`
- `cronograma capilar`
- `óleo capilar`

### `cuidados-depilacao`

- `depilador feminino`

### `feminino-geral`

- Sem palavra-chave direta; usado como fallback/default.

### `lingerie-e-intimos`

- `calcinha`
- `camisola`
- `lingerie`
- `pijama`
- `sutia`

### `maquiagem-geral`

- `maquiagem`

### `maquiagem-labios`

- `batom`
- `gloss labial`

### `maquiagem-olhos`

- `delineador`
- `máscara de cílios`
- `paleta de sombras`
- `rímel`

### `maquiagem-organizacao`

- `necessaire`
- `organizador maquiagem`

### `maquiagem-pele`

- `base maquiagem`
- `blush`
- `corretivo`

### `maquiagem-pinceis-e-esponjas`

- `esponja maquiagem`
- `pincel maquiagem`

### `moda-calcas`

- `calca`
- `calca alfaiataria`
- `calca cargo`
- `calca flare`
- `calca jeans`
- `calca legging`
- `calca moletom`
- `calca pantalona`
- `calca wide leg`

### `moda-casual`

- `look casual`

### `moda-conjuntos`

- `conjunto`
- `conjunto calca e blusa`
- `conjunto cropped e saia`
- `conjunto short e blusa`

### `moda-evangelica`

- `moda evangelica`
- `saia evangelica`
- `vestido evangelico`

### `moda-festa`

- `look festa`
- `vestido festa`

### `moda-fitness`

- `conjunto academia`
- `legging academia`
- `moda fitness`
- `roupa academia`
- `shorts academia`
- `top academia`
- `top fitness`

### `moda-geral`

- `look`
- `moda`
- `roupa`
- `roupas`

### `moda-gestante`

Sem palavra-chave direta; permanece bloqueado pelos termos proibidos e excluído da política diária.

### `moda-inverno`

- `cardigan`
- `casaco`
- `conjunto moletom`
- `jaqueta`
- `jaqueta couro`
- `jaqueta jeans`
- `moletom`
- `sueter`
- `tricot`

### `moda-macacoes-e-macaquinhos`

- `macacao`
- `macaquinho`

### `moda-ofertas-e-basicos`

- `roupa barata`
- `roupa promocao`
- `roupas atacado`
- `roupas shopee`

### `moda-partes-de-cima`

- `blusa`
- `blusinha`
- `body`
- `body canelado`
- `body renda`
- `camisa`
- `camiseta`
- `cropped`
- `cropped basico`
- `cropped canelado`
- `regata`
- `t shirt`
- `top`

### `moda-plus-size`

- `blusa plus size`
- `calca plus size`
- `moda plus size`
- `vestido plus size`

### `moda-praia`

- `biquini`
- `kimono`
- `maio`
- `moda praia`
- `saida de praia`

### `moda-saias-e-shorts`

- `saia`
- `saia curta`
- `saia jeans`
- `saia longa`
- `saia midi`
- `saia plissada`
- `short`
- `short saia`
- `shorts jeans`

### `moda-social-e-trabalho`

- `blazer`
- `camisa social`
- `look trabalho`
- `roupa elegante`
- `roupa social`

### `moda-vestidos`

- `vestido`
- `vestido canelado`
- `vestido casual`
- `vestido curto`
- `vestido envelope`
- `vestido estampado`
- `vestido longo`
- `vestido midi`
- `vestido tubinho`

### `skincare-facial`

- `hidratante facial`
- `limpeza facial`
- `máscara facial`
- `protetor solar facial`
- `skincare`
- `sérum facial`

### `unhas-manicure`

- `cabine unha`
- `esmalte gel`
- `lixa elétrica unha`
- `unhas gel`
