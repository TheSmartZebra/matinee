// The film strip on the front page: takes the marked scene out, or puts it back.
(() => {
  const reel = document.getElementById("reel"), button = document.getElementById("cut"), say = document.getElementById("cut-say");
  if (!reel || !button) return;
  button.hidden = false;
  button.addEventListener("click", () => {
    const out = reel.classList.toggle("cut");
    button.textContent = out ? "Put it back" : "Take it out";
    say.textContent = out ? "The film closes up where the scene was." : "The red part is the scene you don’t want.";
  });
})();
