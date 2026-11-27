import * as THREE from './vendor/three.module.js';
import { createCars, stepCars, dock } from './bumper-physics.js';

const COLORS = ['#55ddd2', '#ff957a', '#b3a0ff', '#ffd373'];
export function createBumperArena(scene, x, z, { box, sphere, cylinder, sign }, reducedMotion) {
  const root = new THREE.Group(); root.name='bumper-arena'; root.position.set(x, .08, z); scene.add(root);
  box(root,10.6,.22,8.6,'#283951',0,.03,0);
  box(root,10,.03,8,'#52637e',0,.16,0);
  for (let i=-4;i<=4;i++) box(root,.025,.02,7.8,'#72849c',i,.19,0);
  for (let i=-3;i<=3;i++) box(root,9.8,.02,.025,'#72849c',0,.19,i);
  for (const side of [-1,1]) {
    box(root,.18,.44,8.3,'#1b253a',side*5.1,.36,0);
    box(root,.05,.045,8.1,'#6bf3de',side*5.1,.6,0);
    box(root,10.3,.44,.18,'#1b253a',0,.36,side*4.1);
    box(root,10.1,.045,.05,'#bba6ff',0,.6,side*4.1);
    for (const end of [-1,1]) {
      cylinder(root,.09,.09,2.7,'#33445e',side*5.1,1.4,end*4.1);
      sphere(root,.16,side<0?'#6bf3de':'#ffc877',side*5.1,2.8,end*4.1);
    }
  }
  // Open entrance in front of the four parking bays.
  box(root,2.2,.5,.25,'#52637e',0,.37,-4.1);
  box(root,2.2,.05,1.2,'#a9b8cf',0,.16,-4.5);
  sign(root,'XE ĐIỆN ĐỤNG',0,3.1,4.1,6.5);
  sign(root,'4 XE · 60 GIÂY',0,1.15,-4.25,3.5);
  const cars = createCars();
  const meshes = cars.map((car,index) => {
    const group = new THREE.Group(); group.name=`bumper-car-${index+1}`; root.add(group);
    const bumper = new THREE.Mesh(new THREE.TorusGeometry(.64,.14,10,32),new THREE.MeshStandardMaterial({color:'#171e2e',roughness:.55}));
    bumper.rotation.x=Math.PI/2; bumper.scale.y=1.22; bumper.position.y=.32; group.add(bumper);
    const hull=sphere(group,1,COLORS[index],0,.49,0,24,16); hull.scale.set(.63,.29,.75);
    const seat=sphere(group,1,'#293249',0,.69,-.25); seat.scale.set(.4,.27,.36);
    const back=sphere(group,1,'#e3e9f3',0,.87,-.48); back.scale.set(.4,.38,.12);
    box(group,.7,.07,.32,'#263348',0,.87,.35);
    const wheel=new THREE.Mesh(new THREE.TorusGeometry(.18,.035,8,20),new THREE.MeshStandardMaterial({color:'#152137'}));
    wheel.position.set(0,1.02,.36); wheel.rotation.x=-.6; group.add(wheel);
    for (const side of [-1,1]) {
      sphere(group,.09,'#f9ffe7',side*.37,.58,.62);
      sphere(group,.06,'#ff606e',side*.36,.53,-.66);
    }
    cylinder(group,.025,.025,1.7,'#a2b6c9',0,1.5,-.65);
    sphere(group,.07,COLORS[index],0,2.4,-.65);
    sign(group,String(index+1),0,.67,.76,.42);
    const flash=new THREE.Mesh(new THREE.RingGeometry(.8,1.05,24),new THREE.MeshBasicMaterial({color:COLORS[index],transparent:true,opacity:0,side:THREE.DoubleSide}));
    flash.rotation.x=-Math.PI/2; flash.position.y=.23; group.add(flash);
    return { group, wheel, flash };
  });
  const gate = { x, z:z-4.8 };
  let state={rides:[],server_time:Date.now()/1000,duration:60}, received=performance.now(), accumulator=0;
  const riders = new Map();
  const now = () => state.server_time+(performance.now()-received)/1000;
  function release(character) {
    if (!character.bumperVisit) return false;
    character.bumperVisit=null; character.riding=false;
    character.ring.visible=true; character.group.position.y=.1;
    character.legL.rotation.x=character.legR.rotation.x=0;
    // Walk out through the entrance before taking the office corridors.
    character.route=[{x:character.group.position.x,z:z-2.3},gate,{x:gate.x,z:z-5.5}];
    character.destination=character.route.at(-1);
    character.bumperExiting=true;
    return true;
  }
  return {
    gate, cars, root,
    sync(next, characters) {
      state=next || state; received=performance.now(); riders.clear();
      const active=new Map(state.rides.filter(r=>r.status==='active').map(r=>[r.agent_id,r]));
      for (const character of characters) {
        const ride=active.get(character.id);
        if (ride && !character.data.task && !character.summoning) {
          riders.set(ride.car,character);
          if (character.bumperVisit!==ride.visit_id) {
            character.bumperVisit=ride.visit_id;
            character.riding=false; character.bumperExiting=false;
            const p=dock(ride.car), car=cars[ride.car];
            Object.assign(car,{...p,vx:0,vz:0,heading:0,target:null,age:0,seed:parseInt(ride.visit_id.replaceAll('-','').slice(0,8),16)||ride.car+1});
            // Returning to an ongoing ride after refresh restores its passenger immediately.
            if (now()>=ride.starts_at) character.riding=true;
            else {
              character.route=[gate,{x:x+p.x,z:z+p.z}];
              character.destination=character.route.at(-1);
            }
          }
        } else release(character);
      }
    },
    queuePoint(character) {
      const queue=state.rides.filter(r=>r.status!=='active');
      const index=Math.max(0,queue.findIndex(r=>r.agent_id===character.id));
      return { x:x+2.8-Math.min(index,5)*1.05, z:z-7.95+Math.floor(index/6)*1.1 };
    },
    release,
    tick(delta) {
      const t=now();
      for (let index=0;index<cars.length;index++) {
        const car=cars[index], character=riders.get(index);
        const ride=state.rides.find(r=>r.car===index && r.status==='active');
        car.active=Boolean(ride && character?.riding && t>=ride.starts_at && t<ride.ends_at);
        car.paused=reducedMotion || Boolean(character?.talking);
        car.returning=Boolean(ride && ride.ends_at-t<8);
        if (!ride && !car.active) { Object.assign(car,{...dock(index),vx:0,vz:0,heading:0}); }
      }
      accumulator=Math.min(.15,accumulator+delta);
      while (accumulator>=1/60) { stepCars(cars,1/60); accumulator-=1/60; }
      cars.forEach((car,index)=>{
        const mesh=meshes[index];
        mesh.group.position.set(car.x,0,car.z); mesh.group.rotation.y=car.heading;
        mesh.wheel.rotation.z=Math.sin(car.age)*.22;
        mesh.flash.material.opacity=reducedMotion?0:car.hit*1.5;
        mesh.flash.scale.setScalar(1+(1-car.hit/.45)*.4);
      });
    },
    seat(character, camera) {
      if (!character.bumperVisit || character.data.task || character.summoning) return false;
      const ride=state.rides.find(r=>r.visit_id===character.bumperVisit);
      if (!ride) return false;
      const car=cars[ride.car];
      if (!character.riding) {
        // Low frame rates must not consume the paid round while walking to the seat.
        if (character.route.length && !reducedMotion && now()<ride.starts_at) return false;
        character.riding=true;
      }
      character.walking=false; character.route=[]; character.ring.visible=false;
      character.group.position.set(x+car.x,.04,z+car.z);
      character.group.rotation.y=character.talking ? Math.atan2(camera.position.x-character.group.position.x,camera.position.z-character.group.position.z) : car.heading;
      character.legL.rotation.x=character.legR.rotation.x=-1.25;
      character.armL.rotation.x=character.armR.rotation.x=-.8;
      character.head.rotation.z=reducedMotion?0:Math.sin(car.age*3)*car.hit*.15;
      return true;
    },
  };
}

export function installBumperPanel(mount, focusArena, refresh) {
  const panel=mount.querySelector('[data-office-panel="bumper"]');
  const select=panel.querySelector('select'), form=panel.querySelector('form'), status=panel.querySelector('[role="status"]');
  panel.querySelector('[data-bumper-focus]').addEventListener('click',focusArena);
  form.addEventListener('submit',async event=>{
    event.preventDefault(); const button=form.querySelector('button'); button.disabled=true;
    try {
      const response=await fetch(`/companies/${mount.dataset.company}/bumper-cars/invite`,{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({csrf:mount.dataset.csrf,agent_id:select.value})});
      const result=await response.json(); if(!response.ok) throw Error(result.error || `HTTP ${response.status}`);
      status.textContent='Đã mời nhân viên tới quầy. Vé chỉ trừ xu khi có xe để lên chơi.'; await refresh();
    } catch(error) { status.textContent=error.message; }
    finally { button.disabled=false; }
  });
  const el=(tag,text)=>{const node=document.createElement(tag); if(text!==undefined)node.textContent=text;return node;};
  let state, received;
  function render() {
    if(!state) return;
    const t=state.server_time+(performance.now()-received)/1000;
    panel.querySelector('[data-bumper-price]').textContent=`${state.price} xu / vé · ${state.duration} giây · ${state.capacity} xe`;
    const list=panel.querySelector('[data-bumper-riders]'); list.replaceChildren();
    const active=state.rides.filter(r=>r.status==='active');
    for(let i=0;i<state.capacity;i++) {
      const ride=active.find(r=>r.car===i), card=el('div'); card.className='bumper-seat'; card.style.setProperty('--car-color',COLORS[i]);
      card.append(el('strong',`🚙 Xe ${i+1}`),el('span',ride?ride.name:'Đang trống'));
      if(ride) {
        card.append(el('small',t<ride.starts_at?`Lên xe · ${Math.max(0,Math.ceil(ride.starts_at-t))}s`:`Còn ${Math.max(0,Math.ceil(ride.ends_at-t))}s`));
        const progress=el('progress'); progress.max=state.duration;progress.value=Math.max(0,ride.ends_at-t);progress.setAttribute('aria-label',`Thời gian còn lại xe ${i+1}`);card.append(progress);
      }
      list.append(card);
    }
    const queue=panel.querySelector('[data-bumper-queue]'); queue.replaceChildren();
    for(const ride of state.rides.filter(r=>r.status!=='active')) queue.append(el('li',`${ride.name} · ${ride.status==='queued'?'Đợi xe trống':'Đang tới quầy'}`));
    if(!queue.children.length) queue.append(el('li','Hàng chờ đang trống.'));
  }
  setInterval(()=>{if(!panel.hidden)render();},1000);
  return (next,agents)=>{
    state=next;received=performance.now();render();
    const selected=select.value; select.replaceChildren(el('option','Chọn nhân viên rảnh')); select.options[0].value='';
    for(const agent of agents.filter(a=>!a.task && !a.wallet?.visit)) {
      const option=el('option',`${agent.name} · ${agent.wallet?.balance || 0} xu`); option.value=agent.id; select.append(option);
    }
    select.value=selected;
  };
}
