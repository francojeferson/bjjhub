// Botão com data-copiar="#id": copia o texto do campo. Sem permissão, deixa o texto selecionado.
document.querySelectorAll("[data-copiar]").forEach((botao) => {
  botao.addEventListener("click", async () => {
    const campo = document.querySelector(botao.dataset.copiar);
    campo.select();
    try {
      await navigator.clipboard.writeText(campo.value);
      botao.textContent = "Copiado";
    } catch {
      botao.textContent = "Texto selecionado: copie pelo menu";
    }
  });
});
