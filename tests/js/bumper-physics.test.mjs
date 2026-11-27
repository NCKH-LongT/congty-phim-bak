import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
// The website serves ES modules without a Node package.json.
const source = await readFile(new URL('../../ai_neo/static/bumper-physics.js', import.meta.url), 'utf8');
const { createCars, stepCars, LIMIT_X, LIMIT_Z, RADIUS } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
const cars = createCars();
cars.forEach(car => { car.active=true; });
let contacts=0;
const start=cars.map(car=>({x:car.x,z:car.z}));
for(let frame=0;frame<60*120;frame++) {
  contacts+=stepCars(cars,1/60).length;
  for(const car of cars) {
    assert.ok([car.x,car.z,car.vx,car.vz].every(Number.isFinite));
    assert.ok(Math.abs(car.x)<=LIMIT_X+.001 && Math.abs(car.z)<=LIMIT_Z+.001,'car escaped arena');
  }
}
assert.ok(contacts>0,'no collisions in two minutes');
assert.ok(cars.every((car,i)=>Math.hypot(car.x-start[i].x,car.z-start[i].z)>.3),'car never moved');
const headOn=createCars().slice(0,2);
Object.assign(headOn[0],{x:-.7,z:0,vx:1,vz:0,active:true,target:{x:3,z:0},nextTurn:10});
Object.assign(headOn[1],{x:.7,z:0,vx:-1,vz:0,active:true,target:{x:-3,z:0},nextTurn:10});
assert.ok(stepCars(headOn,1/60).length>0);
assert.ok(headOn[0].vx<0 && headOn[1].vx>0,'cars did not bounce');
assert.ok(Math.hypot(headOn[0].x-headOn[1].x,headOn[0].z-headOn[1].z)>=RADIUS*2);
cars.forEach(car=>{car.paused=true;});
const paused=cars.map(car=>[car.x,car.z]);
stepCars(cars,1/60);
assert.deepEqual(cars.map(car=>[car.x,car.z]),paused,'paused/reduced-motion cars moved');
console.log('Bumper physics: bounds, movement, collisions and pause OK');
