// Original example sheet. Same raster surface as a user-imported reference.
window.samplePage = function(c,n) {
  c.width=1680;c.height=2216;
  const p=c.getContext('2d');p.scale(2,2);
  const blue='#2852b0',ink='#172d48',mid='#445873';
  const text=(s,x,y,size=23,color=ink,bold=false,serif=false)=>{
    p.fillStyle=color;p.font=(bold?'bold ':'')+size+'px '+(serif?'"Times New Roman",serif':'"Microsoft YaHei",sans-serif');p.fillText(s,x,y)
  };
  function line(x,y,X,Y,col='#d8e0eb',w=1){p.strokeStyle=col;p.lineWidth=w;p.beginPath();p.moveTo(x,y);p.lineTo(X,Y);p.stroke()}
  function box(x,y,w,h,r,col){
    p.beginPath();p.moveTo(x+r,y);p.arcTo(x+w,y,x+w,y+h,r);p.arcTo(x+w,y+h,x,y+h,r);p.arcTo(x,y+h,x,y,r);p.arcTo(x,y,x+w,y,r);p.fillStyle=col;p.fill()
  }
  function num(i,y,s){box(59,y-30,39,39,10,'#e8efff');text(i,72,y,24,blue,true);text(s,116,y,24,ink,true)}
  p.fillStyle='#fff';p.fillRect(0,0,840,1108);
  text('阿蓝  /  练习示例',60,64,18,blue,true);text('数学     ·     0'+n,663,64,18,mid);
  line(60,89,780,89);
  if(n===1){
    text('函数与导数',60,164,46,ink,true);text('请在右侧答题纸上写出计算过程。',62,217,22,mid);
    num(1,296,'已知函数 f (x) = x² − 2x − 3，图像如下。');
    text('（1）求图像与 x 轴的交点坐标。',103,355);
    text('（2）求曲线在点 P (3, 0) 处的切线方程。',103,406);
    box(111,448,650,376,18,'#f6f9ff');
    p.save();p.beginPath();p.rect(125,462,620,340);p.clip();
    const X=x=>368+85*x,Y=y=>594-43*y;
    for(let x=-3;x<=4;x++)line(X(x),473,X(x),790,'#e3eaf5');
    for(let y=-4;y<=2;y++)line(148,Y(y),718,Y(y),'#e3eaf5');
    line(149,Y(0),722,Y(0),mid,1.8);line(X(0),792,X(0),470,mid,1.8);
    line(722,594,710,587,mid,1.8);line(722,594,710,601,mid,1.8);
    line(368,470,361,482,mid,1.8);line(368,470,375,482,mid,1.8);
    text('x',721,621,25,mid,false,true);text('y',339,483,25,mid,false,true);text('O',344,620,21,mid,false,true);
    p.setLineDash([6,6]);line(X(1),594,X(1),Y(-4),'#7e91ba',1.7);line(368,Y(-4),X(1),Y(-4),'#7e91ba',1.7);p.setLineDash([]);
    text('1',447,579,21,mid,false,true);text('−4',333,Y(-4)+5,21,mid,false,true);
    p.beginPath();for(let x=-1.63;x<=3.64;x+=.01)p.lineTo(X(x),Y(x*x-2*x-3));p.strokeStyle='#3266da';p.lineWidth=4.7;p.stroke();
    for(const x of [-1,3]){p.beginPath();p.arc(X(x),594,6.8,0,Math.PI*2);p.fillStyle=blue;p.fill()}
    text('P (3, 0)',630,573,24,blue,true,true);text('y = f (x)',526,742,26,blue,false,true);p.restore();
    num(2,904,'求函数 g (x) = x² sin x 的导数。');text('写出所用的求导法则，并计算 g ′(π)。',116,962);
  }else{
    text('等式与线性方程',60,164,46,ink,true);text('按步骤解题，完成后将答案代回原式。',62,217,22,mid);
    num(1,300,'解下列方程，写出移项和化简过程。');
    text('2x + 3 = 11',285,416,45,blue,false,true);
    num(2,551,'判断下面的推导是否正确，并说明原因。');
    box(112,596,642,235,16,'#f4f7ff');
    ['3x − 6 = 12','3x = 12 − 6','x = 2'].forEach((s,i)=>text(s,304,658+i*64,33,ink,false,true));
    num(3,918,'将方程  5x + 4 = 2x − 8  的解代回检验。')
  }
  line(60,1037,780,1037);text('自主练习',60,1074,17,mid);text(n+'   /   2',726,1074,17,mid);
};
