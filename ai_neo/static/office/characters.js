import { isWorking } from './work-state.js';
// Character meshes, nameplates and uploaded asset bindings.
import * as THREE from '../vendor/three.module.js';
import { replaceCharacterModel } from '../character-model.js';

export function createCharacters(office) {
  const { data } = office;
  function updateNameplate(character) {
    const { nameplate, data: agent } = character;
    const canvas = nameplate.material.map.image;
    const context = canvas.getContext('2d');
    const wallet = agent.wallet || {};
    const level = Math.max(1, Math.min(4, Number(wallet.level) || 1));
    const mood = wallet.mood || 'bình thường';
    const rankColors = ['#94a9b9', '#7acbff', '#b9a0ff', '#ffd477'];
    const moodColors = { vui: '#67e2b1', 'bình thường': '#a8bdcf', đói: '#ffb86c', buồn: '#8aa8ff' };
    const compactName = agent.name.replace(/^Liêm's\s*/u, '').replace(/^Quản lý\s*/u, 'QL ');
    const displayName = compactName.length > 20 ? `${compactName.slice(0, 19)}…` : compactName;
    context.clearRect(0, 0, 512, 96);
    context.fillStyle = '#102331f5'; context.beginPath(); context.roundRect(3, 3, 506, 90, 17); context.fill();
    context.strokeStyle = rankColors[level - 1]; context.lineWidth = 5;
    context.beginPath(); context.roundRect(3, 3, 506, 90, 17); context.stroke();
    context.textAlign = 'center'; context.textBaseline = 'middle';
    context.fillStyle = '#ffffff'; context.font = '800 40px system-ui, sans-serif';
    context.fillText(displayName, 256, 33, 465);
    context.fillStyle = moodColors[mood] || moodColors['bình thường'];
    context.beginPath(); context.arc(66, 73, 8, 0, Math.PI * 2); context.fill();
    context.fillStyle = '#d5e6ed'; context.font = '700 24px system-ui, sans-serif';
    context.fillText(`B${level} · ${wallet.completed ?? 0} việc · ${mood}`, 270, 72, 390);
    nameplate.material.map.needsUpdate = true;
  }

  const skinColors = ['#f1bf9d', '#d79b79', '#ad745c', '#f4ceaa', '#c6896e', '#e6b391', '#8d5d4d', '#dcae8f'];
  const hairColors = ['#21334b', '#502e34', '#d59b59', '#2d292f', '#76605a', '#172b32', '#4a3e6c', '#a14a40'];
  const outfitColors = ['#4f82b8', '#8d64b5', '#e17f70', '#6f9e79', '#cc9c52', '#5ba4a9', '#db839a', '#7188cd'];
  const characters = [];
  const characterById = new Map();
  const raycastTargets = [];
  office.staff.characterAssets = data.character_assets || [];

  function createCharacter(agent, index) {
    const room = office.world.roomById.get(agent.department_id) || office.world.roomCenters[0] || { x: 0, z: 0 };
    const group = new THREE.Group();
    const style = agent.appearance % 8;
    const body = outfitColors[style];
    const skin = skinColors[style];
    const hair = hairColors[style];
    office.world.oval(group, body, 0, .72, 0, .34, .45, .24);
    office.world.oval(group, '#f5e7dc', 0, 1.04, .09, .16, .10, .16);
    office.world.oval(group, skin, 0, 1.14, 0, .105, .12, .105);
    const head = new THREE.Group(); head.position.y = 1.46; group.add(head);
    office.world.oval(head, skin, 0, 0, 0, .37, .40, .33);
    const hairCap = office.world.oval(head, hair, 0, .245, -.055, .38, style % 2 ? .22 : .26, .34);
    hairCap.rotation.z = (style % 3 - 1) * .12;
    office.world.oval(head, hair, style % 2 ? .21 : -.2, .21, .12, .17, .12, .18).rotation.z = -.3;
    if (style % 3 === 0) office.world.oval(head, hair, -.32, -.06, -.08, .09, .29, .14);
    if (style % 3 === 1) office.world.oval(head, hair, .32, -.04, -.08, .09, .27, .14);
    const eyeL = office.world.oval(head, '#fffaf3', -.14, .045, .307, .075, .069, .028);
    const eyeR = office.world.oval(head, '#fffaf3', .14, .045, .307, .075, .069, .028);
    office.world.oval(head, '#253448', -.14, .04, .335, .032, .044, .014);
    office.world.oval(head, '#253448', .14, .04, .335, .032, .044, .014);
    office.world.oval(head, '#ffffff', -.151, .06, .348, .011, .014, .008);
    office.world.oval(head, '#ffffff', .129, .06, .348, .011, .014, .008);
    const browL = office.world.faceLine(head, [[-.205,.155,.305],[-.14,.169,.326],[-.08,.15,.315]], hair, .016);
    const browR = office.world.faceLine(head, [[.08,.15,.315],[.14,.169,.326],[.205,.155,.305]], hair, .016);
    office.world.oval(head, skin, 0, -.058, .335, .045, .052, .04);
    const smile = office.world.faceLine(head, [[-.115,-.142,.31],[0,-.19,.338],[.115,-.142,.31]], '#884d55', .018);
    const frown = office.world.faceLine(head, [[-.10,-.185,.31],[0,-.135,.338],[.10,-.185,.31]], '#884d55', .017);
    const neutralMouth = office.world.faceLine(head, [[-.08,-.16,.325],[0,-.165,.34],[.08,-.16,.325]], '#884d55', .016);
    const mouth = office.world.oval(head, '#884d55', 0, -.16, .335, .055, .060, .018);
    const blushL = office.world.oval(head, '#dd8f91', -.245, -.09, .25, .055, .025, .013);
    const blushR = office.world.oval(head, '#dd8f91', .245, -.09, .25, .055, .025, .013);
    const tearL = office.world.oval(head, '#84cced', -.20, -.08, .315, .023, .045, .015);
    const tearR = office.world.oval(head, '#84cced', .20, -.08, .315, .023, .045, .015);
    const armL = new THREE.Group(); armL.position.set(-.36, .96, 0); group.add(armL);
    const armR = new THREE.Group(); armR.position.set(.36, .96, 0); group.add(armR);
    for (const [arm, side] of [[armL, -1], [armR, 1]]) {
      office.world.oval(arm, body, side * .05, -.25, 0, .105, .30, .105).rotation.z = side * .14;
      office.world.oval(arm, skin, side * .09, -.51, .005, .09, .10, .085);
    }
    const legL = new THREE.Group(); legL.position.set(-.15, .39, 0); group.add(legL);
    const legR = new THREE.Group(); legR.position.set(.15, .39, 0); group.add(legR);
    for (const leg of [legL, legR]) {
      office.world.oval(leg, '#39465b', 0, -.18, 0, .12, .26, .13);
      office.world.oval(leg, '#f3eee7', 0, -.35, .075, .14, .07, .20);
    }
    const builtInParts = [...group.children];
    const ring = new THREE.Mesh(new THREE.RingGeometry(.43, .52, 32), new THREE.MeshBasicMaterial({ color: isWorking(agent) ? '#f5bb62' : '#69e2c9', side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = .075;
    group.add(ring);
    const nameplate = office.world.sign(group, agent.name, 0, 2.25, 0, 4.1, 'name');
    nameplate.userData.agentId = agent.id;
    group.position.set(room.x + [-2, -.7, .7, 2][index % 4], .1, room.z + 1.2);
    office.world.scene.add(group);
    group.traverse((child) => { if (child.isMesh) { child.userData.agentId = agent.id; raycastTargets.push(child); } });
    raycastTargets.push(nameplate);
    const character = { id: agent.id, data: agent, group, room, index, ring, nameplate, armL, armR, legL, legR,
      head, eyeL, eyeR, browL, browR, smile, frown, neutralMouth, mouth,
      blushL, blushR, tearL, tearR, talking: false, pendingReply: false,
      route: [], dwell: Math.random() * 6, walking: false, destination: null, place: null,
      summoning: false, encounterId: null, builtInParts, arrivedKey: null, arrivalPending: false };
    characters.push(character);
    characterById.set(agent.id, character);
    updateNameplate(character);
    replaceCharacterModel(character, office.staff.characterAssets.find((asset) => asset.id === agent.character_asset_id), raycastTargets);
    return character;
  }
  data.agents.forEach(createCharacter);
  office.world.bumperArena.sync(data.bumper_cars, characters);
  return { updateNameplate, characters, characterById, raycastTargets };
}
