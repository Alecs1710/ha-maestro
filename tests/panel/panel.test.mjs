import {test} from "node:test";
import assert from "node:assert/strict";
class Element {
  children=[]; listeners={};
  attachShadow(){this.shadowRoot=new Element();}
  append(...kids){this.children.push(...kids);}
  replaceChildren(...kids){this.children=kids;}
  addEventListener(name,fn){this.listeners[name]=fn;}
  setAttribute(name,value){this[name]=value;}
  querySelectorAll(){return [];}
}
globalThis.HTMLElement=Element;
globalThis.document={createElement:()=>new Element()};
globalThis.customElements={get:()=>null,define(){}};
const {MaestroPanel}=await import("../../custom_components/maestro/frontend/maestro-panel.js");
function panel(){
  const p=new MaestroPanel();
  p._pools=[]; p._shapes=[];
  p.hass={states:{"light.a":{attributes:{}}},callWS:async()=>[]};
  return p;
}
test("editable include and exclude rows keep only and nested pools",()=>{
  const p=panel();
  p.edit("pool",{id:"all",name:"All",include:[{target:{}}],exclude:[]});
  const form=[...p._live].find(f=>f.schema.some(s=>s.name==="only"));
  form.listeners["value-changed"]({stopPropagation(){},detail:{value:{target:{area_id:"work"},pools:["a"],only:["light"]}}});
  assert.deepEqual(p._editing.item.include,[{target:{area_id:["work"],pool_id:["a"]},only:["light"]}]);
});
test("blueprint and pool slot editors",()=>{
  const p=panel(),shape={id:"outlet",name:"Outlet",slots:[{name:"mode",make:"switch"}]};
  p._shapes=[shape];
  p.edit("shape",shape);
  assert.ok([...p._live].some(f=>f.data.kind==="made"));
  p.edit("pool",{id:"a",name:"A",shape:"outlet",include:[],exclude:[]});
  assert.ok([...p._live].some(f=>f.schema.some(s=>s.name==="mode")));
});
test("preview uses the current draft",async()=>{
  const p=panel(),calls=[];
  p.call=async(action,{item})=>{calls.push([action,item.name]);return ["light.a"];};
  p.edit("pool");
  p._editing.item.name="Room";
  p._draw();
  await new Promise(resolve=>setTimeout(resolve,200));
  assert.deepEqual(calls,[["preview","Room"]]);
});
