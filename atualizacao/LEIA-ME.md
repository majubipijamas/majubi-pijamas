# Atualização diária do catálogo

1. `MAJUBI_CELULAR=... MAJUBI_TOKEN=... node atualizacao/coletar.js <pasta>`: entra no catálogo do fornecedor e baixa `produtos.json` e `detalhes.json`. O celular de login e a chave do fornecedor não ficam neste repositório, que é público.
2. `python3 atualizacao/atualizar.py <pasta>`: atualiza `produtos.js` (tamanhos em estoque, preços, cores que saíram, produtos novos com fotos) e grava `<pasta>/relatorio.json`.
3. Revisar no relatório as descrições novas (`novas`) e as frases marcadas (`revisar`). Uma frase para lojista ou com o nome do fornecedor vira uma regra nova em `textos.json`; depois rode o passo 2 de novo.
4. Conferir o site no navegador, fazer o commit e o push. O GitHub Pages publica em 1 ou 2 minutos.

Regras fixas: preço de venda = custo × `marcacao` (no `index.html`); nomes sem "do quarto pra rua"; descrições falando com a cliente final; sem as sacolas de embalagem.
