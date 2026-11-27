const PRODUCTS=[
 {id:1,name:"Trail Backpack",price:49.99,desc:"Lightweight 25L daypack"},
 {id:2,name:"Steel Bottle",price:19.5,desc:"Insulated 750ml bottle"},
 {id:3,name:"Headlamp",price:29.0,desc:"300 lumen rechargeable lamp"}];
const get=(k,d)=>JSON.parse(localStorage.getItem(k)||JSON.stringify(d));
const set=(k,v)=>localStorage.setItem(k,JSON.stringify(v));
const picture=p=>'data:image/svg+xml,'+encodeURIComponent(
 `<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120"><rect width="240" height="120" fill="#dde5ef"/><text x="120" y="66" text-anchor="middle" font-family="Arial" font-size="18" fill="#1f2d47">${p.name}</text></svg>`);
const bagText=()=>`Bag (${get('cart',[]).length})`;
function updateBag(){const l=document.getElementById('bag');if(l)l.textContent=bagText()}
function header(){document.body.insertAdjacentHTML('afterbegin',
 `<header><span class="logo">TrailMart</span><nav aria-label="Main">
  <a href="index.html">Items</a><a href="cart.html" id="bag">${bagText()}</a>
  <a href="register.html">Account</a></nav></header>`)}
document.addEventListener('DOMContentLoaded',header);
