import os
from arango import ArangoClient
import uuid
from app.core.config import settings

ARANGO_HOST = settings.ARANGO_HOST
ARANGO_DB = settings.ARANGO_DB
ARANGO_USER = settings.ARANGO_USER
ARANGO_PASSWORD = settings.ARANGO_PASSWORD

def get_arango_db():
    client = ArangoClient(hosts=ARANGO_HOST)
    db = client.db(ARANGO_DB, username=ARANGO_USER, password=ARANGO_PASSWORD)
    return db

def init_graph_db():
    client = ArangoClient(hosts=ARANGO_HOST)
    sys_db = client.db('_system', username=ARANGO_USER, password=ARANGO_PASSWORD)
    
    if not sys_db.has_database(ARANGO_DB):
        sys_db.create_database(ARANGO_DB)
        
    db = get_arango_db()
    
    # Define Document Collections (Nodes)
    doc_collections = ["vendors", "purchase_orders", "invoices", "materials"]
    for col in doc_collections:
        if not db.has_collection(col):
            db.create_collection(col)
            
    # Define Edge Collections
    edge_collections = ["issued_po", "billed_invoice", "supplies_material"]
    for ecol in edge_collections:
        if not db.has_collection(ecol):
            db.create_collection(ecol, edge=True)
            
    # Define Graph
    if not db.has_graph("procurement_graph"):
        db.create_graph("procurement_graph",
            edge_definitions=[
                {
                    "edge_collection": "issued_po",
                    "from_vertex_collections": ["vendors"],
                    "to_vertex_collections": ["purchase_orders"]
                },
                {
                    "edge_collection": "billed_invoice",
                    "from_vertex_collections": ["vendors"],
                    "to_vertex_collections": ["invoices"]
                },
                {
                    "edge_collection": "supplies_material",
                    "from_vertex_collections": ["vendors"],
                    "to_vertex_collections": ["materials"]
                }
            ]
        )
    return db

def safe_key(value):
    # ArangoDB _key must be a string and contain only [a-zA-Z0-9_:.@()+-]
    import re
    if not value:
        return str(uuid.uuid4())
    key = re.sub(r'[^a-zA-Z0-9_:.@()+-]', '_', str(value))
    return key[:254] # Max length is 254

def add_vendor_node(db, vname, attributes):
    key = safe_key(vname)
    col = db.collection("vendors")
    if not col.has(key):
        attributes["_key"] = key
        attributes["vname"] = vname
        col.insert(attributes)
    else:
        doc = col.get(key)
        doc.update(attributes)
        col.update(doc)
    return f"vendors/{key}"

def add_po_node(db, po_number, attributes, vendor_key):
    key = safe_key(po_number)
    col = db.collection("purchase_orders")
    if not col.has(key):
        attributes["_key"] = key
        attributes["po_number"] = po_number
        col.insert(attributes)
    
    if vendor_key:
        v_key = safe_key(vendor_key)
        edges = db.collection("issued_po")
        edge_key = safe_key(f"{v_key}_{key}")
        if not edges.has(edge_key):
            edges.insert({
                "_key": edge_key,
                "_from": f"vendors/{v_key}",
                "_to": f"purchase_orders/{key}"
            })
    return f"purchase_orders/{key}"

def add_invoice_node(db, inv_num, attributes, vendor_key, materials=None):
    key = safe_key(inv_num)
    col = db.collection("invoices")
    if not col.has(key):
        attributes["_key"] = key
        attributes["inv_num"] = inv_num
        col.insert(attributes)
        
    if vendor_key:
        v_key = safe_key(vendor_key)
        edges = db.collection("billed_invoice")
        edge_key = safe_key(f"{v_key}_{key}")
        if not edges.has(edge_key):
            edges.insert({
                "_key": edge_key,
                "_from": f"vendors/{v_key}",
                "_to": f"invoices/{key}"
            })
            
    if vendor_key and materials:
        v_key = safe_key(vendor_key)
        mat_col = db.collection("materials")
        mat_key = safe_key(materials)
        if not mat_col.has(mat_key):
            mat_col.insert({"_key": mat_key, "material": materials})
            
        supplies = db.collection("supplies_material")
        supplies_key = safe_key(f"{v_key}_{mat_key}")
        if not supplies.has(supplies_key):
            supplies.insert({
                "_key": supplies_key,
                "_from": f"vendors/{v_key}",
                "_to": f"materials/{mat_key}"
            })

    return f"invoices/{key}"

def generate_graph_summary(db):
    try:
        vendors = db.collection("vendors").count()
        pos = db.collection("purchase_orders").count()
        invoices = db.collection("invoices").count()
        materials = db.collection("materials").count()
        
        summary = f"Knowledge Graph Summary:\n"
        summary += f"- {vendors} Vendors connected to:\n"
        summary += f"- {pos} Purchase Orders (issued_po)\n"
        summary += f"- {invoices} Invoices (billed_invoice)\n"
        summary += f"- {materials} Unique Materials supplied (supplies_material)\n"
        return summary
    except Exception as e:
        return f"Could not generate graph summary: {str(e)}"

def export_graph_to_html(db):
    try:
        # Create graphs directory
        services_dir = os.path.dirname(os.path.abspath(__file__))
        backend_dir = os.path.dirname(os.path.dirname(services_dir))
        graphs_dir = os.path.join(backend_dir, "graphs")
        os.makedirs(graphs_dir, exist_ok=True)
        
        nodes = []
        edges = []
        
        # 1. Fetch Vendors
        if db.has_collection("vendors"):
            for doc in db.collection("vendors").all():
                vname = doc.get("vname", doc.get("_key"))
                nodes.append({
                    "id": f"vendors/{doc['_key']}",
                    "label": vname,
                    "title": f"Vendor: {vname}<br>City: {doc.get('vcity', 'N/A')}",
                    "group": "vendor"
                })
                
        # 2. Fetch Purchase Orders
        if db.has_collection("purchase_orders"):
            for doc in db.collection("purchase_orders").all():
                po_number = doc.get("po_number", doc.get("_key"))
                nodes.append({
                    "id": f"purchase_orders/{doc['_key']}",
                    "label": f"PO: {po_number}",
                    "title": f"PO Number: {po_number}<br>Qty: {doc.get('qty', 'N/A')}",
                    "group": "po"
                })
                
        # 3. Fetch Invoices
        if db.has_collection("invoices"):
            for doc in db.collection("invoices").all():
                inv_num = doc.get("inv_num", doc.get("_key"))
                nodes.append({
                    "id": f"invoices/{doc['_key']}",
                    "label": f"Inv: {inv_num}",
                    "title": f"Invoice: {inv_num}<br>Amount: {doc.get('total_amount', 'N/A')}",
                    "group": "invoice"
                })
                
        # 4. Fetch Materials
        if db.has_collection("materials"):
            for doc in db.collection("materials").all():
                material = doc.get("material", doc.get("_key"))
                nodes.append({
                    "id": f"materials/{doc['_key']}",
                    "label": material,
                    "title": f"Material: {material}",
                    "group": "material"
                })
                
        # 5. Fetch Edges
        edge_collections = ["issued_po", "billed_invoice", "supplies_material"]
        for ecol in edge_collections:
            if db.has_collection(ecol):
                for edge in db.collection(ecol).all():
                    lbl = ""
                    if ecol == "issued_po":
                        lbl = "issued"
                    elif ecol == "billed_invoice":
                        lbl = "billed"
                    elif ecol == "supplies_material":
                        lbl = "supplies"
                    edges.append({
                        "from": edge["_from"],
                        "to": edge["_to"],
                        "label": lbl
                    })
                    
        import json
        nodes_json = json.dumps(nodes, indent=2)
        edges_json = json.dumps(edges, indent=2)
        
        # HTML Template with beautiful modern visual layout
        html_template = f"""<!DOCTYPE html>
<html>
<head>
  <title>SpendGuard AI - Relationship Graph</title>
  <script type="text/javascript" src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
  <style type="text/css">
    body {{
      margin: 0;
      padding: 0;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      background-color: #f8fafc;
      color: #1e293b;
      overflow: hidden;
      height: 100vh;
    }}
    #header {{
      position: absolute;
      top: 20px;
      left: 20px;
      z-index: 10;
      background: rgba(255, 255, 255, 0.95);
      backdrop-filter: blur(8px);
      padding: 15px 25px;
      border-radius: 12px;
      box-shadow: 0 4px 20px -2px rgba(0, 0, 0, 0.1);
      border: 1px solid #e2e8f0;
      max-width: 400px;
    }}
    h1 {{
      margin: 0 0 5px 0;
      font-size: 20px;
      font-weight: 700;
      color: #4f46e5;
    }}
    p {{
      margin: 0 0 10px 0;
      font-size: 13px;
      color: #64748b;
      line-height: 1.4;
    }}
    .legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 10px;
      font-size: 11px;
      font-weight: 600;
    }}
    .legend-item {{
      display: flex;
      align-items: center;
      gap: 5px;
      padding: 4px 8px;
      border-radius: 6px;
      background: #f1f5f9;
      border: 1px solid #e2e8f0;
    }}
    .dot {{
      width: 10px;
      height: 10px;
      border-radius: 50%;
    }}
    #mynetwork {{
      width: 100%;
      height: 100%;
      background-color: #f8fafc;
    }}
  </style>
</head>
<body>
  <div id="header">
    <h1>SpendGuard Relation Graph</h1>
    <p>Interactive graph showing relationships between Vendors, Purchase Orders, Invoices, and Materials.</p>
    <div class="legend">
      <div class="legend-item">
        <span class="dot" style="background-color: #3182ce;"></span>
        Vendor
      </div>
      <div class="legend-item">
        <span class="dot" style="background-color: #38a169;"></span>
        PO
      </div>
      <div class="legend-item">
        <span class="dot" style="background-color: #dd6b20;"></span>
        Invoice
      </div>
      <div class="legend-item">
        <span class="dot" style="background-color: #805ad5;"></span>
        Material
      </div>
    </div>
  </div>

  <div id="mynetwork"></div>

  <script type="text/javascript">
    var nodesArray = {nodes_json};
    var edgesArray = {edges_json};

    var container = document.getElementById('mynetwork');
    var data = {{
      nodes: new vis.DataSet(nodesArray),
      edges: new vis.DataSet(edgesArray)
    }};
    
    var options = {{
      nodes: {{
        shape: 'dot',
        size: 16,
        font: {{
          size: 12,
          color: '#1e293b',
          face: 'sans-serif'
        }},
        borderWidth: 2,
        shadow: true
      }},
      edges: {{
        width: 1.5,
        color: {{
          color: '#cbd5e1',
          highlight: '#4f46e5',
          hover: '#94a3b8'
        }},
        arrows: {{
          to: {{ enabled: true, scaleFactor: 0.8 }}
        }},
        hoverWidth: 1.5
      }},
      groups: {{
        vendor: {{
          color: {{ background: '#ebf8ff', border: '#3182ce' }},
          size: 20
        }},
        po: {{
          color: {{ background: '#f0fff4', border: '#38a169' }}
        }},
        invoice: {{
          color: {{ background: '#fffaf0', border: '#dd6b20' }}
        }},
        material: {{
          color: {{ background: '#faf5ff', border: '#805ad5' }}
        }}
      }},
      physics: {{
        stabilization: true,
        barnesHut: {{
          gravitationalConstant: -2000,
          centralGravity: 0.3,
          springLength: 95,
          springConstant: 0.04,
          damping: 0.09
        }}
      }},
      interaction: {{
        hover: true,
        tooltipDelay: 200
      }}
    }};
    
    var network = new vis.Network(container, data, options);
  </script>
</body>
</html>"""
        
        file_path = os.path.join(graphs_dir, "relation_graph.html")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(html_template)
            
        print(f"[SUCCESS] Exported relation graph to {{file_path}}")
        return True
    except Exception as e:
        print(f"[ERROR] Failed to export relation graph: {{e}}")
        return False

