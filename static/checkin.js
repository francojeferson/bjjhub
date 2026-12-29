// Preenche latitude, longitude e precisão antes de enviar um formulário com data-localizar.
// Sem permissão ou sem GPS, o formulário segue vazio e o servidor explica o bloqueio.
document.querySelectorAll("form[data-localizar]").forEach((form) => {
  const botao = form.querySelector("[type=submit]");
  window.addEventListener("pageshow", () => {
    botao.disabled = false;
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    botao.disabled = true;
    const enviar = (posicao) => {
      if (posicao) {
        form.elements.latitude.value = posicao.coords.latitude;
        form.elements.longitude.value = posicao.coords.longitude;
        if (form.elements.precisao) form.elements.precisao.value = posicao.coords.accuracy;
      }
      form.submit(); // submit() não dispara o evento submit de novo
    };
    if (!navigator.geolocation) return enviar(null);
    navigator.geolocation.getCurrentPosition(enviar, () => enviar(null), {
      enableHighAccuracy: true,
      timeout: 15000,
      maximumAge: 0,
    });
  });
});
