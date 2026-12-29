import RFB from "/core/rfb.js";

const screen = document.querySelector("main");
const status = document.querySelector("[role=status]");
const watch = document.querySelector("#watch");
const play = document.querySelector("#play");
const retry = document.querySelector("#retry");
let client;

function mode(control) {
    client.viewOnly = !control;
    watch.setAttribute("aria-pressed", String(!control));
    play.setAttribute("aria-pressed", String(control));
    status.textContent = control ? "Shared control" : "Viewing only";
    if (control) client.focus();
}

function disconnected() {
    watch.disabled = play.disabled = true;
    retry.hidden = false;
    status.textContent = "Disconnected";
}

async function connect() {
    retry.hidden = true;
    status.textContent = "Connecting…";
    const response = await fetch("/key", {headers: {"X-Orcan-Desktop": "1"}, cache: "no-store"});
    if (!response.ok) throw new Error();
    const password = await response.text();
    client = new RFB(screen, "ws://" + location.host + "/websockify", {
        shared: true, credentials: {password}
    });
    client.viewOnly = true;
    client.scaleViewport = true;
    client.resizeSession = false;
    client.addEventListener("connect", () => {
        mode(false);
        watch.disabled = play.disabled = false;
    });
    client.addEventListener("disconnect", disconnected);
}

watch.onclick = () => mode(false);
play.onclick = () => mode(true);
retry.onclick = () => connect().catch(disconnected);
retry.onclick();
