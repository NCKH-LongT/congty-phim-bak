// Small fixed-step, circular-body simulation. No render or network dependencies.
export const RADIUS = .86;
export const LIMIT_X = 5 - RADIUS;
export const LIMIT_Z = 4 - RADIUS;
export const dock = (index) => ({ x: [-3, -1, 1, 3][index], z: -2.3 });
export function createCars() {
  return Array.from({ length: 4 }, (_, index) => ({ ...dock(index), vx: 0, vz: 0,
    heading: 0, active: false, returning: false, paused: false, age: 0, seed: index + 1, hit: 0 }));
}
function random(car) {
  car.seed = (Math.imul(car.seed, 1664525) + 1013904223) >>> 0;
  return car.seed / 4294967296;
}
export function stepCars(cars, dt) {
  // Call at <= 1/60s; the render loop caps catch-up after a hidden tab.
  const hits = [];
  cars.forEach((car, index) => {
    car.hit = Math.max(0, car.hit - dt);
    if (!car.active || car.paused) { car.vx = 0; car.vz = 0; return; }
    car.age += dt;
    if (car.returning) car.target = dock(index);
    else if (!car.target || car.age >= (car.nextTurn || 0) || Math.hypot(car.target.x-car.x,car.target.z-car.z)<.65) {
      car.target = { x: (random(car)*2-1)*3.7, z: (random(car)*2-1)*2.7 };
      car.nextTurn = car.age + 2 + random(car)*3;
    }
    const dx = car.target.x-car.x, dz = car.target.z-car.z, length = Math.hypot(dx,dz);
    const speed = car.returning ? Math.min(2.6,length*2) : 1.9;
    const blend = Math.min(1, dt*2.4);
    car.vx += ((length ? dx/length*speed : 0)-car.vx)*blend;
    car.vz += ((length ? dz/length*speed : 0)-car.vz)*blend;
    car.x += car.vx*dt; car.z += car.vz*dt;
    if (Math.abs(car.x)>LIMIT_X) { car.x=Math.sign(car.x)*LIMIT_X; car.vx*=-.8; car.hit=.35; hits.push(index); }
    if (Math.abs(car.z)>LIMIT_Z) { car.z=Math.sign(car.z)*LIMIT_Z; car.vz*=-.8; car.hit=.35; hits.push(index); }
  });
  // Two passes resolve overlapping clusters without letting a pair tunnel through a wall.
  for (let pass=0; pass<2; pass++) for (let i=0;i<cars.length;i++) for (let j=i+1;j<cars.length;j++) {
    const a=cars[i], b=cars[j];
    if (!a.active && !b.active) continue;
    let dx=b.x-a.x, dz=b.z-a.z, length=Math.hypot(dx,dz);
    if (length>=RADIUS*2) continue;
    if (length<.0001) { dx=1; dz=0; length=1; }
    const nx=dx/length, nz=dz/length;
    const ma=a.active && !a.paused ? 1 : 0, mb=b.active && !b.paused ? 1 : 0;
    if (!ma && !mb) continue;
    const overlap=RADIUS*2-length+.001;
    a.x-=nx*overlap*ma/(ma+mb); a.z-=nz*overlap*ma/(ma+mb);
    b.x+=nx*overlap*mb/(ma+mb); b.z+=nz*overlap*mb/(ma+mb);
    const velocity=(b.vx-a.vx)*nx+(b.vz-a.vz)*nz;
    if (velocity<0) {
      const impulse=-(1+.82)*velocity/(ma+mb);
      a.vx-=nx*impulse*ma; a.vz-=nz*impulse*ma;
      b.vx+=nx*impulse*mb; b.vz+=nz*impulse*mb;
      a.hit=b.hit=.45; hits.push(i,j);
    }
    for (const car of [a,b]) { car.x=Math.max(-LIMIT_X,Math.min(LIMIT_X,car.x)); car.z=Math.max(-LIMIT_Z,Math.min(LIMIT_Z,car.z)); }
  }
  for (const car of cars) if (Math.hypot(car.vx,car.vz)>.15) {
    const angle=Math.atan2(car.vx,car.vz)-car.heading;
    car.heading+=Math.atan2(Math.sin(angle),Math.cos(angle))*Math.min(1,dt*7);
  }
  return hits;
}
