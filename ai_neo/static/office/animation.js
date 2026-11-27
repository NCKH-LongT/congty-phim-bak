import { isWorking } from './work-state.js';
// Render loop, walking, facial expressions and ride seating.
import * as THREE from '../vendor/three.module.js';
import { animateCharacterModel } from '../character-model.js';

export function startAnimation(office) {
  const clock = new THREE.Clock();
  let lastFrame = 0;
  function animateFace(character, elapsed) {
    const mood = character.data.wallet?.mood || 'bình thường';
    const sad = mood === 'buồn';
    const hungry = mood === 'đói';
    const happy = mood === 'vui';
    const speaking = character.pendingReply || office.speech.activeBubbles.some((item) =>
      item.anchor === character.group && !item.bubble.hidden);
    const blinkPhase = (elapsed + character.index * 1.37) % 4.7;
    const blink = blinkPhase < .13 ? Math.max(.1, Math.abs(blinkPhase - .065) / .065) : 1;
    character.eyeL.scale.y = .069 * blink * (hungry ? .65 : 1);
    character.eyeR.scale.y = .069 * blink * (hungry ? .65 : 1);
    character.browL.position.y = character.browR.position.y = sad ? -.025 : happy ? .02 : 0;
    character.browL.rotation.z = sad ? -.15 : 0;
    character.browR.rotation.z = sad ? .15 : 0;
    character.mouth.visible = speaking;
    character.mouth.scale.y = .06 * (speaking ? .65 + Math.abs(Math.sin(elapsed * 9)) * .55 : 1);
    character.smile.visible = happy && !speaking;
    character.frown.visible = (sad || hungry) && !speaking;
    character.neutralMouth.visible = !happy && !sad && !hungry && !speaking;
    character.blushL.visible = character.blushR.visible = happy;
    character.tearL.visible = character.tearR.visible = sad;
    if (sad) {
      character.tearL.position.y = -.08 - (elapsed * .22 % .12);
      character.tearR.position.y = -.08 - ((elapsed * .22 + .06) % .12);
    }
  }
  function animate() {
    requestAnimationFrame(animate);
    const elapsed = clock.getElapsedTime();
    if (document.hidden || elapsed - lastFrame < 1 / 30) return;
    const delta = Math.min(elapsed - lastFrame, .1);
    lastFrame = elapsed;
    for (const place of office.world.leisure) place.seller.arm.rotation.z = -.55 + Math.sin(elapsed * 2) * .18;
    office.walking.updateEncounters();
    office.handoffs.stage();
    office.world.bumperArena.tick(delta);
    for (const character of office.staff.characters) {
      animateFace(character, elapsed);
      animateCharacterModel(character, delta, elapsed, character.pendingReply || office.speech.activeBubbles.some((item) => item.anchor === character.group && !item.bubble.hidden));
      if (office.world.bumperArena.seat(character, office.world.camera)) continue;
      if (character.talking) {
        character.group.rotation.y = Math.atan2(office.world.camera.position.x - character.group.position.x,
          office.world.camera.position.z - character.group.position.z);
        character.armL.rotation.x = 0;
        character.armR.rotation.x = -.45 + Math.sin(elapsed * 5) * .22;
        character.legL.rotation.x = 0;
        character.legR.rotation.x = 0;
        character.head.rotation.z = Math.sin(elapsed * 2) * .04;
        character.head.rotation.x = -.16;
        character.group.position.y = .1;
        continue;
      }
      character.head.rotation.x = 0;
      const encounter = character.encounterId ? office.speech.encounters.get(character.encounterId) : null;
      if (encounter && encounter.phase !== 'approach') {
        const other = encounter.first === character
          ? encounter.second?.group || encounter.vendor?.seller.group : encounter.first.group;
        if (other) character.group.rotation.y = Math.atan2(other.position.x - character.group.position.x,
          other.position.z - character.group.position.z);
        character.armR.rotation.x = -.3 + Math.sin(elapsed * 3) * .15;
        character.legL.rotation.x = 0;
        character.legR.rotation.x = 0;
        character.group.position.y = .1;
        continue;
      }
      if (!isWorking(character.data) && !character.summoning && !encounter && character.route.length === 0
          && !character.bumperVisit && !character.bumperExiting && Number.isInteger(character.place) && Date.now() >= (character.arrivalRetryAt || 0)) {
        office.walking.arriveAtShop(character);
      }
      const next = character.route[0];
      if (next && !office.world.reducedMotion) {
        const dx = next.x - character.group.position.x;
        const dz = next.z - character.group.position.z;
        const length = Math.hypot(dx, dz);
        if (length < .13) {
          character.route.shift();
          if (!character.route.length) character.dwell = 8 + Math.random() * 12;
        } else {
          const step = Math.min(length, delta * (character.summoning ? 2.35 : 1.65) * (character.data.wallet?.hunger >= 75 ? .55 : 1));
          character.group.position.x += dx / length * step;
          character.group.position.z += dz / length * step;
          character.group.rotation.y = Math.atan2(dx, dz);
        }
      }
      if (character.bumperExiting && (character.route.length === 0 || office.world.reducedMotion)) {
        character.bumperExiting = false;
        if (office.world.reducedMotion) character.group.position.set(office.world.bumperArena.gate.x, .1, office.world.bumperArena.gate.z);
        if (character.summoning) office.walking.routeTo(character,character.room.x + [-2.2, 0, 2.2][character.index % 3],character.room.z+.7);
        else office.walking.chooseLeisure(character, true);
      }
      if (character.summoning && character.route.length === 0) {
        office.selection.summonedCharacter = null;
        character.summoning = false;
        office.selection.focus(character.id);
        continue;
      }
      character.walking = !office.world.reducedMotion && character.route.length > 0;
      const stride = character.walking ? Math.sin(elapsed * 10 + character.index) * .32 : 0;
      character.legL.rotation.x = stride;
      character.legR.rotation.x = -stride;
      character.armL.rotation.x = -stride * .75;
      character.armR.rotation.x = stride * .75;
      const atLeisure = !character.walking && !isWorking(character.data);
      const activity = character.data.activity || '';
      const sad = character.data.wallet?.mood === 'buồn';
      character.head.rotation.z = atLeisure ? Math.sin(elapsed * 1.5 + character.index) * .05 : 0;
      if (atLeisure && activity.startsWith('Đang ăn')) {
        character.armR.rotation.x = -.9 + Math.sin(elapsed * 4 + character.index) * .25;
      } else if (atLeisure && character.place === 3 && activity.startsWith('Đang chơi')) {
        character.armL.rotation.x = -1 + Math.sin(elapsed * 5) * .5;
        character.armR.rotation.x = -1 - Math.sin(elapsed * 5) * .5;
      } else if (atLeisure && character.place === 4) {
        character.armR.rotation.x = -.45 + Math.sin(elapsed * 2) * .2;
      }
      if (atLeisure && sad) {
        character.armL.rotation.x = -1.2;
        character.armR.rotation.x = -1.2;
      }
      character.group.position.y = .1 + (character.walking ? Math.abs(Math.sin(elapsed * 10 + character.index)) * .055 :
        atLeisure && character.place === 3 && !character.data.wallet?.visit ? Math.abs(Math.sin(elapsed * 5)) * .12 : 0);
    }
    office.camera.updateFollow(delta);
    office.world.renderer.render(office.world.scene, office.world.camera);
    office.speech.positionBubbles();
  }
  animate();
}
