const PRODUCTS=[
 {id:1,name:"Trail Backpack",price:49.99,desc:"Lightweight 25L daypack"},
 {id:2,name:"Steel Bottle",price:19.5,desc:"Insulated 750ml bottle"},
 {id:3,name:"Headlamp",price:29.0,desc:"300 lumen rechargeable lamp"}];
const get=(k,d)=>JSON.parse(localStorage.getItem(k)||JSON.stringify(d));
const set=(k,v)=>localStorage.setItem(k,JSON.stringify(v));
function header(){document.body.insertAdjacentHTML('afterbegin',
 `<header><span class="logo">TrailMart</span>
  <a href="index.html">Items</a><a href="cart.html">Bag (${get('cart',[]).length})</a>
  <a href="register.html">Acct</a></header>`)}
document.addEventListener('DOMContentLoaded',header);
