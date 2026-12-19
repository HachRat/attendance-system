// The lecturer's session page: shows the QR code and the live list of students present.

const qrBox = document.getElementById("qr");
const statusUrl = qrBox.dataset.statusUrl;   // set in session.html
const REFRESH_SECONDS = 5;

const qr = new QRCode("qr", { width: 320, height: 320 });
let shownUrl = "";


async function refresh() {
  const response = await fetch(statusUrl);
  const data = await response.json();

  // Only redraw the QR code when the address really changed (every 2 minutes).
  if (data.url !== shownUrl) {
    shownUrl = data.url;
    qr.makeCode(data.url);
  }

  document.getElementById("count").textContent = data.names.length;
  document.getElementById("total").textContent = data.total;

  const list = document.getElementById("names");
  list.replaceChildren(...data.names.map(function (name) {
    const item = document.createElement("li");
    item.textContent = name;
    return item;
  }));
}


refresh();
setInterval(refresh, REFRESH_SECONDS * 1000);
