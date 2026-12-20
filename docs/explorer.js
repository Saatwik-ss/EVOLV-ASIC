const byId = id => document.getElementById(id);
const { a, b, target, design, net, plot } = Object.fromEntries(
  ['a','b','target','design','net','plot'].map(id => [id, byId(id)])
);
const fmt = value => value.toLocaleString('en-US');
const pad = (value, digits) => value.toString(16).toUpperCase().padStart(digits, '0');
const methods = {random:'random search',blind:'unguided mutation',learned:'the learned policy'};
let studies, summaries, study, frontier, index, digits;
const svgText = (x,y,t,color='currentColor',size=12,anchor='middle') =>
  `<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${color}" font-size="${size}">${t}</text>`;

function simulate() {
  const circuit = study.designs[index];
  const values = [0,1], depths = [0,0], columns = [-1,-1];
  const valid = [a,b].map(field => {
    const ok = /^[0-9a-f]+$/i.test(field.value) && field.value.length <= digits;
    field.setAttribute('aria-invalid', !ok);
    return ok;
  }).every(Boolean);
  byId('format').textContent = valid ? 'Hexadecimal · ' + study.width + ' bits' : 'Enter 1–' + digits + ' hex digits';
  byId('sum').value = '—';
  if (!valid) {
    net.replaceChildren();
    return;
  }
  const inputs = [a,b].map(field => parseInt(field.value,16));
  for (let bit=0; bit<study.width; bit++) {
    for (const word of inputs) {
      values.push((word >>> bit) & 1);
      depths.push(0);
      columns.push(bit);
    }
  }
  const first = values.length;
  for (const [truth,...pins] of circuit.gates) {
    // The Verilog concatenation lists the most significant selector bit first.
    const key = pins.reduce((v,pin) => 2*v + values[pin],0);
    values.push((truth >>> key) & 1);
    depths.push(1 + Math.max(...pins.map(p => depths[p])));
    columns.push(Math.max(...pins.map(p => columns[p])));
  }
  const out = circuit.outputs.map(pin => values[pin]);
  const sum = out.reduce((s,v,i) => s + v * 2**i,0);
  if (sum !== inputs[0] + inputs[1]) throw Error('Adder mismatch');
  byId('sum').value = pad(sum, digits + 1);
  drawNetwork(circuit, first, depths, columns, values);
}

function drawNetwork(circuit, first, depths, columns, values) {
  const w = net.clientWidth, h = net.clientHeight;
  const last = frontier[index].levels + 1;
  const pitch = w / (study.width + 1);
  const center = bit => (bit + .5)*pitch;
  const y = row => 34 + (h-68)*row/last;
  const coords = [], layers = Array.from({length:last}, () => []);
  const size = Math.min(10, pitch*.19, (h-68)/last*.56);
  const colors = ['#93baff','#efff82'];
  let guides = '', labels = '', nodes = '', wires = ['', ''];
  for (let i=0; i<=study.width; i++) {
    const x = center(i);
    guides += `M${x} 24V${h-24}`;
    if (i<study.width && (pitch>=19 || i%2===0)) labels += svgText(x,17,i,'#e4ecff',pitch<22?10:12);
    labels += svgText(x,h-8,values[circuit.outputs[i]],colors[values[circuit.outputs[i]]],Math.min(16,pitch*1.22));
  }
  for (let i=2; i<first; i++) coords[i] = [center(columns[i]) + (i%2 ? 1:-1)*pitch*.14, y(0)];
  for (let i=first; i<values.length; i++) layers[depths[i]].push(i);
  // Keep bit slices aligned, packing gates sideways only where a column is shared.
  for (let level=1; level<last; level++) {
    const row = layers[level].sort((u,v) => columns[u]-columns[v]);
    const gap = Math.min(size*1.68, w/(row.length+1));
    let prev = 0;
    row.forEach((id,k) => {
      const group = row.filter(v => columns[v]===columns[id]);
      const ideal = center(columns[id]) + (group.indexOf(id)-(group.length-1)/2)*gap;
      prev = Math.max(prev + gap,ideal);
      coords[id] = [prev, y(level)];
    });
    let edge = w;
    for (const id of row.reverse()) {
      edge = Math.min(coords[id][0],edge-gap);
      coords[id][0] = edge;
    }
  }
  function connect(id, end) {
    const [x1,y1] = coords[id], [x2,y2] = end;
    const bend = Math.min((y2-y1)*.48,38);
    wires[values[id]] += `M${x1} ${y1}C${x1} ${y1+bend} ${x2} ${y2-bend} ${x2} ${y2}`;
  }
  for (let i=2; i<values.length; i++) {
    const [x,cy] = coords[i], color=colors[values[i]];
    if (i<first) {
      nodes += `<circle cx="${x}" cy="${cy}" r="${Math.min(3.3,pitch*.085)}" fill="${color}"/>`;
    } else {
      for (const pin of new Set(circuit.gates[i-first].slice(1))) connect(pin,coords[i]);
      nodes += `<rect x="${x-size/2}" y="${cy-size/2}" width="${size}" height="${size}" fill="${color}" stroke="#133fc1" stroke-width=".75"/>`;
    }
  }
  circuit.outputs.forEach((id,i) => {
    connect(id,[center(i),y(last)]);
    nodes += `<circle cx="${center(i)}" cy="${y(last)}" r="${Math.min(4,pitch*.28)}" fill="${colors[values[id]]}"/>`;
  });
  const thin = pitch < 26 || last > 16;
  net.innerHTML = `<path d="${guides}" stroke="#658cf9" stroke-dasharray="2 5" opacity=".55"/>`
    + wires.map((path,i) => `<path d="${path}" fill="none" stroke="${colors[i]}" stroke-width="${thin ? .8 : 1.35}" opacity="${i ? .83 : .55}"/>`).join('')
    + nodes + labels;
}

function scatter() {
  const w = plot.clientWidth, h = plot.clientHeight;
  const points = study.points;
  const bounds = axis => {
    const v = points.map(p => p[axis]);
    const raw = (Math.max(...v) - Math.min(...v))/5;
    const step = [1,2,4,5,10,15,20,25,50,75,100,150,200].find(n => n >= raw) || Math.ceil(raw);
    return [Math.floor(Math.min(...v)/step)*step,Math.ceil(Math.max(...v)/step)*step,step];
  };
  const [x0,x1,dx] = bounds(0), [y0,y1,dy] = bounds(1);
  const x = val => 35 + (w-55)*(val-x0)/(x1-x0);
  const y = val => h-41 - (h-80)*(val-y0)/(y1-y0);
  let s = svgText(0,14,'Logic levels','#465568',12,'start') + svgText(w-3,h-2,'Cells','#465568',12,'end');
  for (let j=y0;j<=y1;j+=dy) {
    s += svgText(23,y(j)+4,j,'#465568',11,'end') + `<path d="M35 ${y(j)}H${w-20}" stroke="#c5ccd5"/>`;
  }
  for (let j=x0;j<=x1;j+=dx) s+=svgText(x(j),h-21,j,'#465568',11);
  for (const [c,d] of points) s += `<circle cx="${x(c)}" cy="${y(d)}" r="2.3" fill="#8d99a9" opacity=".72"/>`;
  const steps = frontier.map(({cells,levels},i) => i ? 'H'+x(cells)+'V'+y(levels) : 'M'+x(cells)+' '+y(levels)).join('');
  s += `<path d="${steps}" stroke="#133fc1" fill="none" stroke-width="1.6"/>`;
  frontier.forEach(({cells,levels},i) => {
    s+=`<circle cx="${x(cells)}" cy="${y(levels)}" fill="#133fc1" r="4"/>`;
    if(i===index) s+=`<circle cx="${x(cells)}" cy="${y(levels)}" r="9" fill="none" stroke="#133fc1" stroke-width="2"/>`;
  });
  plot.innerHTML = s + frontier.map(({cells,levels}) =>
    `<circle class="point" cx="${x(cells)}" cy="${y(levels)}" r="12" fill="transparent"><title>${cells} cells · ${levels} levels</title></circle>`).join('');
  // Neighboring hit areas can overlap at narrow widths. Choose the nearest marker.
  plot.onclick = event => {
    const rect = plot.getBoundingClientRect();
    const distances = frontier.map(({cells,levels}) =>
      Math.hypot(event.clientX-rect.left-x(cells),event.clientY-rect.top-y(levels)));
    const nearest = Math.min(...distances);
    if (nearest<=13) inspect(distances.indexOf(nearest));
  };
}

function inspect(i) {
  index = (i + frontier.length) % frontier.length;
  design.selectedIndex = index;
  const {cells, levels, method, seed, step, label} = frontier[index];
  byId('dimensions').textContent = design.value;
  byId('position').textContent = (frontier.length-index) + ' / ' + frontier.length;
  byId('hdl').href = 'https://github.com/Saatwik-ss/EVOLV-ASIC/blob/main/results/' +
    (target.value==='scale' ? 'scale/lut4' : target.value) + '/c' + cells + '_d' + levels + '.v';
  byId('detail').textContent = label==='ripple' ? 'The ripple adder served as a control for all three policies.' :
    `This design came from ${methods[method]} at evaluation ${step} of seed ${seed}.`;
  simulate();
  scatter();
}
function switchTarget() {
  study = studies[target.value];
  const result = summaries[target.value];
  digits = study.width/4;
  frontier = result.pooled_front;
  design.replaceChildren(...frontier.map(r => new Option(`${r.cells} cells · ${r.levels} levels`)));
  byId('study').classList.toggle('wide',digits===8);
  for (const field of [a,b]) {
    field.maxLength = digits;
    field.value = field.value.slice(-digits).padStart(digits,'0');
  }
  const scores = ['random','blind','learned'].map(k => result.hv[k]);
  const median = arr => {
    const v = [...arr].sort((a,b) => a-b), m = Math.floor(v.length/2);
    return (v[m]+v[Math.floor((v.length-1)/2)])/2;
  };
  byId('scoreBody').innerHTML = [...study.seeds,'Median'].map((seed,i) => {
    const values = scores.map(list => list[i] ?? median(list));
    return '<tr><th scope="row">'+seed+'</th>'+values.map(n =>
      '<td>'+(n===Math.max(...values) ? '<b>'+fmt(n)+'</b>' : fmt(n))+'</td>').join('')+'</tr>';
  }).join('');
  byId('scoreNote').textContent = `The learned policy beat unguided mutation on ${result.paired_learned_minus.blind.wins} of ${study.seeds.length} seeds.`;
  inspect(frontier.length-1);
}

async function loadStudy() {
  const [data, base, scale] = await Promise.all(['networks.json','summary.json','scale-summary.json'].map(async url => {
    const response = await fetch(url);
    if (!response.ok) throw Error(url);
    return response.json();
  }));
  studies = data;
  summaries = {...base, scale:scale.lut4};
  byId('notice').textContent = '';
  byId('study').hidden = false;
  target.disabled = false;
  switchTarget();
  target.onchange = switchTarget;
  design.onchange = () => inspect(design.selectedIndex);
  byId('prev').onclick = () => inspect(index+1);
  byId('next').onclick = () => inspect(index-1);
  a.oninput = b.oninput = simulate;
  byId('sample').onclick = () => {
    for (const field of [a,b]) field.value = pad(Math.floor(Math.random()*2**study.width),digits);
    simulate();
  };
  new ResizeObserver(() => {simulate(); scatter()}).observe(net);
}
loadStudy().catch(() => {
  byId('study').hidden = true;
  byId('notice').textContent = 'Unable to load the circuits. Reload this page or open the study files below.';
});
