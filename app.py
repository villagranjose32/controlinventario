from flask import Flask, request, jsonify
from flask_cors import CORS 
import mysql.connector
from datetime import datetime

# --- CONFIGURACIÓN DE LA APLICACIÓN Y SEGURIDAD ---

app = Flask(__name__)
CORS(app) # Habilitar CORS para todas las rutas (Crucial para que el frontend funcione)

# Configuración de la Base de Datos MariaDB
DB_CONFIG = {
    'host': 'localhost',  
    'user': 'root',  # <<< VERIFICAR CREDENCIALES
    'password': 'root',  # <<< VERIFICAR CREDENCIALES
    'database': 'inventario_app' 
}

# Contraseña Secreta (Debe coincidir con la de FRONTEND_PASSWORD en index.html)
PASSWORD_SECRETA_STOCK = "SuperStock2025" 
LOW_STOCK_THRESHOLD = 5 

# --- FUNCIONES DE BASE DE DATOS ---

def get_db_connection():
    """Establece la conexión a MariaDB."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except mysql.connector.Error as err:
        print(f"Error al conectar con MariaDB: {err}")
        return None

def setup_database():
    """Función de configuración básica al iniciar."""
    conn = get_db_connection()
    if conn is None:
        return
    conn.close()

# --- RUTAS DE LA APLICACIÓN ---

@app.route('/')
def index():
    return "Backend de Inventario en funcionamiento."

@app.route('/cargar_stock', methods=['POST'])
def cargar_stock():
    """Ruta para actualizar o registrar un producto y su stock. Requiere contraseña."""
    data = request.get_json()
    
    # 1. Validación de Contraseña
    password_ingresada = data.get('password')
    if password_ingresada != PASSWORD_SECRETA_STOCK:
        return jsonify({'success': False, 'message': 'Error de Autenticación: Contraseña de stock incorrecta.'}), 401

    # 2. Obtener y validar datos
    barcode = data.get('barcode')
    nombre = data.get('producto')
    descripcion = data.get('descripcion')
    
    try:
        precio = float(data.get('precio'))
        costo = float(data.get('costo')) 
        cantidad = int(data.get('cantidad'))
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'Precio, Costo o Cantidad no válidos.'}), 400

    if not all([barcode, nombre, descripcion, precio, costo, cantidad]):
        return jsonify({'success': False, 'message': 'Faltan datos obligatorios.'}), 400

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Fallo la conexión con la Base de Datos.'}), 500

    cursor = conn.cursor(dictionary=True)

    try:
        # 3. Buscar Producto existente (FOR UPDATE para manejo de concurrencia)
        cursor.execute("SELECT stock FROM productos WHERE codigo_barras = %s FOR UPDATE", (barcode,))
        producto = cursor.fetchone()

        if producto:
            # Producto EXISTENTE: Actualizar Stock y datos (incluyendo costo)
            nuevo_stock = producto['stock'] + cantidad
            
            sql = """
                UPDATE productos 
                SET nombre = %s, descripcion = %s, precio = %s, costo_unitario = %s, stock = %s 
                WHERE codigo_barras = %s
            """
            cursor.execute(sql, (nombre, descripcion, precio, costo, nuevo_stock, barcode))
            mensaje = f"Stock actualizado. Cantidad cargada: {cantidad}. Nuevo Stock: {nuevo_stock}"

        else:
            # Producto NUEVO: Insertar
            sql = """
                INSERT INTO productos (codigo_barras, nombre, descripcion, precio, costo_unitario, stock) 
                VALUES (%s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (barcode, nombre, descripcion, precio, costo, cantidad))
            mensaje = f"Nuevo producto registrado con Stock Inicial: {cantidad}"

        conn.commit()
        return jsonify({'success': True, 'message': mensaje})

    except mysql.connector.Error as err:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error en Base de Datos: {err}'}), 500
    finally:
        cursor.close()
        conn.close()

@app.route('/reporte_stock', methods=['GET'])
def reporte_stock():
    """Devuelve la lista de todos los productos y su stock para el reporte."""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Fallo la conexión con la Base de Datos.'}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        # Selecciona todos los productos (solo nombre y stock para el reporte)
        cursor.execute("SELECT nombre, stock FROM productos ORDER BY nombre ASC")
        productos = cursor.fetchall()
        
        return jsonify({'success': True, 'productos': productos})
            
    except mysql.connector.Error as err:
        return jsonify({'success': False, 'message': f'Error en Base de Datos: {err}'}), 500
    finally:
        cursor.close()
        conn.close()

@app.route('/reporte_caja', methods=['POST'])
def reporte_caja():
    """Devuelve el total de ventas, CMV y ganancias netas en un rango de fecha y hora."""
    data = request.get_json()
    
    # Datos de Fecha/Hora recibidos del frontend
    fecha_inicio_str = data.get('fecha_inicio')
    hora_inicio_str = data.get('hora_inicio') 
    fecha_fin_str = data.get('fecha_fin')
    hora_fin_str = data.get('hora_fin') 

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Fallo la conexión con la Base de Datos.'}), 500

    cursor = conn.cursor(dictionary=True)
    
    try:
        # 1. Definición de Rango: Si no se proveen fechas/horas, usamos el día y hora actual.
        if not all([fecha_inicio_str, hora_inicio_str, fecha_fin_str, hora_fin_str]):
            # Reporte por defecto: solo el día de hoy (desde 00:00:00 hasta el momento actual)
            fecha_actual = datetime.now().strftime("%Y-%m-%d")
            
            rango_sql = "fecha BETWEEN %s AND %s"
            
            # Construimos los DATETIME para el día actual, desde el inicio hasta ahora
            dt_inicio = f"{fecha_actual} 00:00:00"
            dt_fin = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            params = (dt_inicio, dt_fin) 
            
            rango_display = f"Día Actual ({datetime.now().strftime('%d/%m/%Y')} hasta {datetime.now().strftime('%H:%M')})"
            
        else:
            # Reporte por rango de fecha y hora (usando los datos enviados)
            rango_sql = "fecha BETWEEN %s AND %s"
            
            # Combinamos fecha y hora para crear los objetos DATETIME de inicio y fin
            dt_inicio = f"{fecha_inicio_str} {hora_inicio_str}:00"
            dt_fin = f"{fecha_fin_str} {hora_fin_str}:00"

            # Verificación básica
            if dt_inicio >= dt_fin:
                return jsonify({'success': False, 'message': 'El tiempo de inicio debe ser anterior al tiempo de fin.'}), 400
            
            params = (dt_inicio, dt_fin) 
            
            # Formatear el mensaje del rango para el frontend
            inicio_fmt = datetime.strptime(dt_inicio, '%Y-%m-%d %H:%M:%S').strftime("%d/%m/%Y %H:%M")
            fin_fmt = datetime.strptime(dt_fin, '%Y-%m-%d %H:%M:%S').strftime("%d/%m/%Y %H:%M")
            rango_display = f"Del {inicio_fmt} al {fin_fmt}"
        
        # 2. Construcción y Ejecución de la Consulta
        sql = f"""
            SELECT 
                IFNULL(SUM(total_venta), 0.00) AS total_venta_periodo,
                IFNULL(SUM(total_cmv), 0.00) AS total_cmv_periodo,
                IFNULL(SUM(ganancia_neta), 0.00) AS total_ganancia_periodo
            FROM ventas
            WHERE {rango_sql}
        """
        
        cursor.execute(sql, params)
        reporte = cursor.fetchone()
        
        # 3. Devolver el resultado
        return jsonify({
            'success': True, 
            'reporte': reporte,
            'rango_display': rango_display
        })
            
    except mysql.connector.Error as err:
        return jsonify({'success': False, 'message': f'Error en Base de Datos: {err}'}), 500
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error en la lógica del reporte: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()


@app.route('/obtener_producto/<string:barcode>', methods=['GET'])
def obtener_producto(barcode):
    """Busca y devuelve la información de un producto, incluyendo el costo unitario."""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Fallo la conexión con la Base de Datos.'}), 500

    cursor = conn.cursor(dictionary=True)
    try:
        sql = "SELECT codigo_barras, nombre, descripcion, precio, stock, costo_unitario FROM productos WHERE codigo_barras = %s"
        cursor.execute(sql, (barcode,))
        producto = cursor.fetchone()

        if producto:
            return jsonify({'success': True, 'product': producto})
        else:
            return jsonify({'success': False, 'message': 'Producto no encontrado.'}), 404
            
    except mysql.connector.Error as err:
        return jsonify({'success': False, 'message': f'Error en Base de Datos: {err}'}), 500
    finally:
        cursor.close()
        conn.close()


@app.route('/confirmar_venta', methods=['POST'])
def confirmar_venta():
    """Procesa el carrito de compras, registra la venta, calcula la ganancia y descuenta el stock."""
    data = request.get_json()
    carrito_data = data.get('carrito')
    
    if not carrito_data:
        return jsonify({'success': False, 'message': 'El carrito de ventas está vacío.'}), 400

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Fallo la conexión con la Base de Datos.'}), 500

    cursor = conn.cursor(dictionary=True)
    
    try:
        conn.start_transaction() 
        total_venta = 0.0
        total_cmv = 0.0
        carrito_final = {}

        # 1. Pre-verificación de Stock y obtención de datos finales
        for barcode, item in carrito_data.items():
            cantidad_vendida = int(item['quantity'])
            
            # Bloqueo de fila y obtención de datos, incluyendo costo.
            sql_select = "SELECT stock, nombre, precio, costo_unitario FROM productos WHERE codigo_barras = %s FOR UPDATE"
            cursor.execute(sql_select, (barcode,)) 
            producto_db = cursor.fetchone()
            
            if not producto_db or producto_db['stock'] < cantidad_vendida:
                conn.rollback()
                stock_disp = producto_db['stock'] if producto_db else 0
                nombre_prod = producto_db['nombre'] if producto_db else 'Producto Desconocido'
                return jsonify({
                    'success': False, 
                    'message': f"Stock insuficiente para {nombre_prod}. Disponible: {stock_disp}"
                }), 409

            # Almacenar datos para el registro
            precio_unitario = float(producto_db['precio'])
            costo_unitario = float(producto_db['costo_unitario'])
            
            total_venta += precio_unitario * cantidad_vendida
            total_cmv += costo_unitario * cantidad_vendida
            
            carrito_final[barcode] = {
                'quantity': cantidad_vendida,
                'precio_unitario': precio_unitario,
                'costo_unitario': costo_unitario
            }
        
        ganancia_neta = total_venta - total_cmv 
        
        # 2. Registrar Cabecera de Venta (`ventas`)
        sql_venta = "INSERT INTO ventas (fecha, total_venta, total_cmv, ganancia_neta) VALUES (NOW(), %s, %s, %s)"
        cursor.execute(sql_venta, (total_venta, total_cmv, ganancia_neta))
        id_venta = cursor.lastrowid 

        # 3. Descontar Stock y Registrar Detalle
        for barcode, item in carrito_final.items():
            
            cmv_linea = item['costo_unitario'] * item['quantity']
            
            # Insertar en detalle_venta
            sql_detalle = """
                INSERT INTO detalle_venta (id_venta, codigo_barras, cantidad, precio_unitario, costo_unitario_venta, cmv_linea)
                VALUES (%s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql_detalle, (
                id_venta, 
                barcode, 
                item['quantity'], 
                item['precio_unitario'],
                item['costo_unitario'],
                cmv_linea
            ))
            
            # Actualizar el stock
            sql_stock = "UPDATE productos SET stock = stock - %s WHERE codigo_barras = %s"
            cursor.execute(sql_stock, (item['quantity'], barcode))

        conn.commit()
        
        return jsonify({
            'success': True, 
            'message': f'Venta procesada exitosamente. Total: ${total_venta:.2f}',
            'total': total_venta,
            'ganancia': ganancia_neta 
        })

    except mysql.connector.Error as err:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error de Base de Datos durante la venta: {err}'}), 500
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error interno: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()


# --- INICIO DE LA APLICACIÓN ---

if __name__ == '__main__':
    setup_database() 
    app.run(debug=True)