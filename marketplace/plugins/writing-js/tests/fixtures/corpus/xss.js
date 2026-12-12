/* global document */
const html = location.hash.slice(1);
document.write(html);
const root = document.getElementById("root");
if (root !== null) {
  root.innerHTML = html;
  root.outerHTML = html;
  root.insertAdjacentHTML("beforeend", html);
}
