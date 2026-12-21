/* Original sprites on an independent pixel grid. The scenery is a separate empty plate. */
(() => {
  const colors = [
    ['#7d303a','#d44446','#ff9776','#fdf5d9','#ac3236'],
    ['#164488','#5281e1','#a4d6ff','#e6f7ff','#3566bc'],
    ['#152136','#364466','#798caf','#f5ffff','#1d62a1'],
    ['#79402d','#b36946','#ffc888','#ffcf39','#bf7226']
  ];
  const ink = '#10192e';
  const baseHead = [
    '      ooooooo     ',
    '    ooHHHHHHHoo   ',
    '   oHHhhhhhhhhHo  ',
    '  oHhhhlllhlhhhHo ',
    '  oHhllhhhhhhhhhHo',
    ' oHhhhhhhhhhhhhHHo',
    ' oHhhhhhHhhhHhhHHo',
    ' oHhhhHHfhHHfHhhHo',
    'oHHhhHffffHfffHhHo',
    ' ooHhHffffffffHHo ',
    '  osHHfoofffooffo ',
    '  osfHfoofffooffo ',
    '   ooHfsffffffsfo ',
    '     ossfffffffo  ',
    '      ooossssoo   '
  ];
  function character(g,i,step,blink,working,mirror) {
    let [H,h,l,C,J]=colors[i];
    const pal={o:ink,H,h,l,C,J,s:'#f5a577',f:'#ffe1b3',w:'#fff',b:'#41517b',d:'#232d4d',y:'#ffcf3d'};
    function box(x,y,w,h,color){g.fillStyle=color;g.fillRect(x,y,w,h)}
    function art(x,y,lines) {
      lines.forEach((line,r)=>[...line].forEach((k,c)=>{ if(pal[k]) box(x+c,y+r,1,1,pal[k]); }));
    }
    box(2,23,16,2,'#1f284851');box(4,22,12,4,'#1f284841');
    if(mirror){g.translate(20,0);g.scale(-1,1)}
    art(5,19,['oooooooooo','oddbbbdddo','obbbOObbbo']);
    [0,1].forEach(j=>art(5+j*6,21-(step===j?1:0),['obbo','oddo','owwwo','ooooo']));
    const rise=(step>=0?1:0)+(working?1:0);
    g.translate(0,-rise);
    art(3,13,['    oooooo   ','   oCJoCJCo  ','  oCCJooJCCo ',' oCCCJbbJCCCo',' oJCwJwwJCwJo',' ofsCJbCJCsfo',' ooJJJJJJJJoo','   oooooooo  ']);
    if(i===0)art(0,3,[' oooo ','oHhhHo','oHlhHo','oHhhHo','oHHHo ','oHho  ',' oo   ']);
    if(i===3)art(1,6,['  ooooooo',' ohhhhhho',' oHhhhhHo','oHhhhhhhHo','oHhhhhhhHo',' oHhhhHHo','  oooooo']);
    art(1,0,baseHead);
    if(i===1) art(0,2,['     ohhhlhh','  ooHlhhhhhhh','   olhhHhh','  oHhhHh',' ooHhhH','   HhH']);
    if(i===2){
      art(6,9,['oooooooooooo','owwoowowwoow','owwoowoowoow',' oooo  oooo '].map((v,j)=>j===1||j===2?'owwowoowwowo':v));
      box(10,10,1,2,ink);box(16,10,1,2,ink);
    } else if(blink) {box(8,10,9,2,pal.f);box(8,11,2,1,ink);box(14,11,2,1,ink)}
    if(i===3)art(1,0,['     oooooooo','    oyyyyyyyyoo','   oywyyyyyyyyyo','  oywyyyyyyyyyyyo','  oyyyyyyyyyyyyyo','  oyyooooooooooooo','  oooJJyyyyyyyyyyyo','    oooooooooooooo']);
    if(i===0)art(0,5,[' ooo ','oyyyo','oywyo',' ooo ']);
    if(i!==3||working){
      art(10,16-(working?2:0),['  ooooooo',' obwwwwwwo',' owwbbbbwo','ofwwwwwwfo','ossbbbbsoo',' oooooooo']);
    }
  }
  function train(g,x){
    const r=(a,b,w,h,c)=>{g.fillStyle=c;g.fillRect(x+a,b,w,h)};
    const jade='#128f89',edge='#13284a';
    for(let j=0;j<2;j++){
      let s=j*78;
      r(s+4,44,70,5,edge);
      [7,20,52,65].forEach(a=>{r(s+a,47,6,4,ink);r(s+a+1,48,4,1,'#697898')});
      r(s+1,16,74,29,edge);r(s,19,76,25,edge);r(s+4,13,68,4,edge);
      r(s+5,14,66,2,'#b1d4e3');r(s+3,16,70,3,'#7285a5');
      r(s+2,19,72,24,jade);r(s+3,19,70,1,'#adfff3');r(s+3,23,70,15,'#ffe77e');
      r(s+2,32,72,4,'#fff9d0');r(s+3,41,70,2,'#095268');
      for(let i=0;i<6;i++){
        let p=s+4+i*12;
        if(i===1||i===4){r(p-1,21,11,22,edge);r(p,22,9,20,'#ffde72');r(p,37,9,4,jade)}
        r(p,24,9,9,ink);r(p+1,25,7,7,'#345697');
        for(let t=0;t<6;t++){r(p+6-t,25+t,2,1,'#8db6ee')}
        r(p+1,32,7,1,'#b3cbed');
      }
      r(s+4,38,3,2,'#fff1b1');r(s+69,38,3,2,'#f87948');
      r(s+20,11,31,5,edge);r(s+21,12,29,3,'#d7e7ed');r(s+21,14,29,1,'#939eb4');
      let pole=s+(j?54:15);for(let k=0;k<6;k++){
        r(pole+k,11-k,2,1,edge);r(pole+6-k,6-k,2,1,edge);
      }
      r(pole-4,2,12,2,edge);
    }
    r(76,25,2,16,ink);
  }
  function crane(g,x,y,t) {
    const a=t%4, col='#f4fcff',edge='#183166';
    for(let i=-5;i<=5;i++){
      const j=Math.round(y+Math.abs(i)*(a===0?-.95:a===2?.15:-.48));
      g.fillStyle=edge;g.fillRect(x+i,j,1,Math.floor(5-Math.abs(i)/2));
      g.fillStyle=col;g.fillRect(x+i,j+1,1,Math.floor(3-Math.abs(i)/2));
    }
    g.fillStyle=edge;g.fillRect(x+1,y-3,2,5);g.fillRect(x+2,y-4,2,1);g.fillStyle=col;g.fillRect(x+2,y-3,1,4);
  }
  window.station = function(mount,active,action,still){
    const canvas=mount.querySelector('canvas'), g=canvas.getContext('2d');
    const buttons=[...mount.querySelectorAll('button')].slice(0,4);
    const spots=[[87,87,15],[148,88,18],[267,145,2],[266,85,11]];
    const bindings=buttons.map((button,i)=>{
      const onClick=()=>action(i), {left,top,width}=button.style;
      button.addEventListener('click',onClick);
      return ()=>{button.removeEventListener('click',onClick);Object.assign(button.style,{left,top,width});};
    });
    let raf=null,disposed=false,live=null,focus=-1;
    let wall=Math.floor(performance.now()/100), tick=still?0:wall;
    const emotes=spots.map(()=>null);
    const role=v=>Number.isInteger(v)&&v>=0&&v<spots.length;
    function frame(now){
      raf=null;
      if(disposed||!canvas.isConnected||still||live?.paused)return;
      const next=Math.floor(now/100);
      if(next>wall){
        tick+=next-wall;
        wall=next;
        paint();
      }
      schedule();
    }
    function schedule(){
      if(raf===null&&!still&&!live?.paused&&canvas.isConnected)raf=requestAnimationFrame(frame);
    }
    function update(next){
      if(disposed)return;
      const prev=live;
      if(next&&typeof next==='object'){
        live={
          focus:role(next.focus)?next.focus:-1,
          busy:spots.map((_,i)=>i).filter(i=>Array.isArray(next.busy)&&next.busy.includes(i)),
          seq:next.seq, paused:!!next.paused, kind:next.kind, status:next.status
        };
        focus=live.focus;
        const changed=!prev||prev.seq!==live.seq||prev.kind!==live.kind||prev.status!==live.status||prev.focus!==focus;
        if(changed){
          if(still||!prev||live.seq<prev.seq)emotes.fill(null);
          if(['ok','failed','derived'].includes(live.status)){
            const response={tick,status:live.status};
            if(live.status==='derived'&&live.kind==='done'&&focus===-1)emotes.fill(response);
            else if(focus!==-1)emotes[focus]=response;
          }
        }
      }else{
        focus=next;
        live=null;
        if(prev)for(const name of ['focus','busy','seq'])delete canvas.dataset[name];
      }
      // Event updates always paint immediately, even when the animation clock is stopped.
      if(prev?.paused&&!live?.paused)wall=Math.floor(performance.now()/100);
      paint();
      schedule();
    }
    function bubble(i,x,y,response){
      const phase=still?0:(tick+i*2)%8;
      const age=response?tick-response.tick:0;
      const color=response?({ok:'#239864',failed:'#d53a32',derived:'#fbac12'})[response.status]:colors[i][1];
      const rect=(a,b,w,h,c)=>{g.fillStyle=c;g.fillRect(x+a,y+b,w,h);};
      const dot=(a,b,c)=>rect(a,b,1,1,c);
      // A stepped, high-contrast frame stays legible over the water and the train.
      rect(0,2,17,11,ink);rect(2,0,13,15,ink);
      rect(1,2,15,11,color);rect(2,1,13,13,color);
      rect(2,2,13,11,'#fffce4');
      if(response){
        if(response.status==='ok'){
          for(let k=0;k<4;k++)rect(4+k,7+k,2,2,color);
          for(let k=0;k<7;k++)rect(7+k,10-k,2,2,color);
        }else if(response.status==='failed'){
          rect(7,3,3,6,color);rect(7,10,3,2,color);
        }else{
          rect(7,3,3,9,color);rect(4,6,9,3,color);rect(6,5,5,5,color);
          rect(7,6,3,3,'#fff9a0');
        }
        if(!still&&age<5){
          rect(16+age,1-age,3,1,'#fff98c');rect(17+age,-age,1,3,'white');
        }
      }else if(i===0){
        // A moving pencil leaves a line of ink.
        const pen=3+Math.floor(phase/2);
        rect(3,11,pen-1,1,ink);
        for(let k=0;k<7;k++){
          rect(pen+k,9-k,3,3,ink);
          rect(pen+k+1,10-k,1,2,k>4?'#ff7172':'#ffb206');
        }
        dot(pen,11,ink);
      }else if(i===1){
        // Scissors open and close against the page.
        for(const b of [3,8]){
          rect(3,b,5,4,ink);rect(4,b+1,3,2,'#5ea2ff');dot(5,b+1,'#efffff');
        }
        for(let k=0;k<7;k++){
          const spread=phase<4?Math.floor(k/2):Math.floor(k/5);
          rect(7+k,6-spread,1,2,ink);rect(7+k,7+spread,1,2,ink);
        }
      }else if(i===2){
        // A judge's mallet hits its block.
        const strike=phase>=4&&phase<6?2:0;
        rect(3,11,8,1,ink);rect(4,10,6,1,'#be6523');
        rect(6,5+strike,8,2,ink);rect(4,3+strike,6,5,ink);
        rect(5,4+strike,4,3,'#b85b2b');rect(6,4+strike,1,3,'#ffdb55');
        if(strike){rect(11,4,1,2,'#d07813');dot(13,5,'#d07813');}
      }else{
        // The bars pulse independently and carry no numerical scale.
        for(let k=0;k<3;k++){
          const h=3+k*2+Math.floor(((phase+k*3)%8)/3);
          rect(3+k*4,12-h,3,h,ink);
          rect(4+k*4,13-h,1,h-1,['#fe8d48','#29c59c','#5aa6ff'][k]);
        }
      }
    }
    function paint(){
      if(!canvas.isConnected)return;
      g.clearRect(0,0,352,184);g.imageSmoothingEnabled=false;
      // Hold at the platform, leave to the right, return on the same rail.
      const p=tick%300;
      let tx=141+(p<=158?0:p<211?Math.pow((p-158)/53,2)*220:p<247?220:Math.pow((300-p)/53,2)*220);
      train(g,Math.floor(tx));
      if(p<140&&tick%32<16){g.fillStyle='#fff7b3';g.fillRect(213,38,3,2);g.fillRect(223,38,3,2)}
      for(let k=0;k<20;k++){
        const x=299+(k*23)%52,y=83+(k*37)%99;
        if((x<321&&y<102)||(y>125&&y<158))continue;
        const r=(tick+13*k)%27;
        if(r<6){
          g.fillStyle='#efffff';g.fillRect(x-1,y,3,1);g.fillRect(x,y-(r%3),1,2*(r%3)+1);
        }
        if(r>=9&&r<=19){g.fillStyle='#d2ffffa6';g.fillRect(x-6+(r-9),y,4,1)}
      }
      crane(g,155+Math.round(10*Math.sin(tick*.065)),153+Math.round(6*Math.cos(tick*.105)),Math.floor(tick/2));
      spots.forEach(([home,floor,dist],i)=>{
        const cycle=(tick+i*19)%104, period=Math.min(24,dist*2);
        const busy=live?.busy.includes(i);
        const response=live&&emotes[i]&&tick-emotes[i].tick<9?emotes[i]:null;
        const walk=!still&&i!==focus&&i!==2&&!busy&&!response;
        let offset=0;
        if(walk)offset=cycle<period?cycle:cycle<48?period:cycle<48+period?48+period-cycle:0;
        const stride=walk&&(cycle<period||(cycle>=48&&cycle<48+period));
        const x=Math.round(home+(i===3?-1:1)*offset*.6),y=floor;
        const working=live?busy&&(still||(tick+2*i)%7<4):i===focus&&tick%13<5;
        g.save();g.translate(x-10,y-25);
        character(g,i,stride?Math.floor(tick/2)%2:-1,(tick+i*8)%41<2,working,walk?(i===3)!==(cycle>=48):i===1);
        g.restore();
        if(i===focus){
          const dy=y-37+(tick%10<5?1:0);
          for(let j=0;j<7;j++){
            for(const [inset,color] of [[-1,'white'],[0,ink],[1,'#ffcd17']]){
              const w=6-j-inset;
              if(w>=0 && (inset!==1||j>0)){g.fillStyle=color;g.fillRect(x-w,dy+j,2*w+1,1)}
            }
          }
          if(tick%22<11){g.fillStyle='#fff7b8';g.fillRect(x+11,y-17,5,1);g.fillRect(x+13,y-19,1,5)}
        }
        if(i===2){g.fillStyle='#fdf3d7';g.fillRect(x-8,y,13,2)}
        if(busy)bubble(i,x+9,y-38+(still?0:((tick+i*2)%10<5?1:0)));
        if(response)bubble(i,busy?x-25:x+9,y-36-Math.min(6,tick-response.tick),response);
        const button=buttons[i];
        if(button){
          // Keep the transparent hit region centred on the moving character.
          const target={left:(x/352*100).toFixed(3)+'%',top:((y+2)/184*100).toFixed(3)+'%',width:live?'13.2%':'10%'};
          for(const key in target)if(button.style[key]!==target[key])button.style[key]=target[key];
        }
      });
      if(live){
        const drawn={focus:String(focus),busy:live.busy.join(','),seq:String(live.seq)};
        for(const key in drawn)if(canvas.dataset[key]!==drawn[key])canvas.dataset[key]=drawn[key];
      }
    }
    update(active);
    function cleanup(){
      if(disposed)return;
      disposed=true;
      if(raf!==null)cancelAnimationFrame(raf);
      if(live)for(const name of ['focus','busy','seq'])delete canvas.dataset[name];
      bindings.forEach(remove=>remove());
    }
    cleanup.update=update;
    return cleanup;
  };
})();
