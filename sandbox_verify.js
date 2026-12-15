const saved=[];
async function saveOrder(id){await new Promise(r=>setTimeout(r,10));saved.push(id);}
async function processOrders(ids){ids.forEach(async id=>{await saveOrder(id);});return saved.length;}
console.log("Q2-extra saveOrder returns Promise:",saveOrder(99) instanceof Promise);
processOrders([1,2,3]).then(n=>console.log("Q2 returned",n,"saved at return",saved.length,"(expected 3)"));
