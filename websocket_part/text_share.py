# 写一个服务器：接收连接的设备，只考虑接收一个设备，不考虑发送
# 登录端只发送，接收端只接收，电脑主机作为接收端
# 考虑8080 和8081端口
# https，本地文件有crt和key

# ==================== 配置参数 ====================
MAX_CONNECTIONS = 10  # 最大允许的连接设备数量

# ==================== 导入模块 ====================
import asyncio
import websockets
import ssl
import http.server
import socketserver
import threading
import os
import json
from pathlib import Path
import datetime
import socket

class TextShareServer:
    def __init__(self, max_connections=MAX_CONNECTIONS):
        self.connected_clients = set()
        self.message_history = []
        self.base_dir = Path(__file__).parent.absolute()
        self.local_ips = []
        self.max_connections = max_connections
        self.connection_lock = asyncio.Lock()
        print(f"设置最大连接数: {self.max_connections}")
        self.get_local_ips()

    def get_local_ips(self):
        """获取本机所有IP地址"""
        self.local_ips = []

        # 获取本机IP地址
        try:
            # 连接到外部地址来获取本机IP
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                main_ip = s.getsockname()[0]
                if main_ip not in self.local_ips:
                    self.local_ips.append(main_ip)
        except:
            pass

        # 获取所有网络接口的IP
        hostname = socket.gethostname()
        try:
            ip_list = socket.gethostbyname_ex(hostname)[2]
            for ip in ip_list:
                if not ip.startswith("127.") and ip not in self.local_ips:
                    self.local_ips.append(ip)
        except:
            pass

        # 添加localhost作为备选
        if not self.local_ips:
            self.local_ips.append("localhost")

        print(f"检测到的本机IP地址: {self.local_ips}")

    def generate_connection_info(self, url):
        """生成连接信息，不使用二维码库"""
        try:
            # 返回URL和连接说明
            return {
                "url": url,
                "connection_method": "text",
                "instructions": f"请在移动设备上打开浏览器并访问上面的地址。\\n由于使用自签名证书，首次访问时可能需要在浏览器中确认安全例外。\\n连接成功后，您可以发送文本消息到此电脑。\\n当前最大支持 {self.max_connections} 个设备同时连接。"
            }
        except Exception as e:
            print(f"生成连接信息失败: {e}")
            return None

    async def handle_websocket(self, websocket):
        """处理WebSocket连接 - 新版本websockets库的处理方式"""
        client_info = f"{websocket.remote_address[0]}:{websocket.remote_address[1]}"

        # 使用锁来确保连接检查和添加是原子操作
        async with self.connection_lock:
            # 检查连接数是否已达到最大限制
            if len(self.connected_clients) >= self.max_connections:
                print(f"拒绝连接 {client_info}: 已达到最大连接数 {self.max_connections}")
                # 发送连接被拒绝的消息
                try:
                    await websocket.send(json.dumps({
                        "type": "error",
                        "message": f"连接被拒绝: 服务器已达到最大连接数 {self.max_connections}",
                        "timestamp": datetime.datetime.now().isoformat(),
                        "is_system_message": True,  # 新增标记
                        "message_source": "system"  # 新增标记
                    }))
                    # 不立即关闭连接，让客户端有时间处理消息
                    await asyncio.sleep(1)
                except Exception as e:
                    print(f"发送拒绝消息时出错: {e}")
                return

            # 添加到连接列表
            self.connected_clients.add(websocket)
            current_count = len(self.connected_clients)

        print(f"客户端连接: {client_info} (当前连接数: {current_count}/{self.max_connections})")

        # 发送欢迎消息
        try:
            await websocket.send(json.dumps({
                "type": "system",
                "sender": "系统",
                "content": f"欢迎连接到聊天室! 当前连接数: {current_count}/{self.max_connections}",
                "timestamp": datetime.datetime.now().isoformat(),
                "is_system_message": True,  # 新增标记
                "message_source": "system"  # 新增标记
            }))
        except Exception as e:
            print(f"发送欢迎消息失败: {e}")

        try:
            # 发送历史消息给新连接的客户端
            for message in self.message_history[-50:]:  # 只发送最近50条消息
                try:
                    await websocket.send(json.dumps(message))
                    # 添加小延迟防止消息过快导致客户端丢失
                    await asyncio.sleep(0.01)
                except Exception as e:
                    print(f"发送历史消息失败: {e}")
                    break

            # 处理来自客户端的消息
            async for message in websocket:
                try:
                    data = json.loads(message)
                    print(f"📨 收到消息 (从 {client_info}): {data}")

                    if data.get('type') == 'message':
                        if 'timestamp' not in data:
                            data['timestamp'] = datetime.datetime.now().isoformat()

                        original_sender = data.get('sender', '未知用户')
                        data['sender'] = f"{original_sender}"
                        data['source_ip'] = client_info
                        data['is_user_message'] = True
                        data['message_source'] = 'user'

                        self.message_history.append(data)
                        if len(self.message_history) > 1000:
                            self.message_history = self.message_history[-1000:]

                        await self.broadcast_message(data, exclude=None)

                except json.JSONDecodeError:
                    print(f"无效的JSON消息 (从 {client_info}): {message}")
                except Exception as e:
                    print(f"处理消息时出错 (从 {client_info}): {e}")
                    import traceback
                    print(f"详细错误: {traceback.format_exc()}")


        except websockets.exceptions.ConnectionClosedOK:
            print(f"客户端正常断开连接: {client_info}")
        except (websockets.exceptions.ConnectionClosedError, websockets.exceptions.ConnectionClosed) as e:
            print(f"客户端异常断开连接: {client_info}, 原因: {e}")
        except Exception as e:
            print(f"WebSocket处理错误 (客户端 {client_info}): {e}")
            import traceback
            print(f"详细错误: {traceback.format_exc()}")
        finally:
            # 从连接列表中移除
            async with self.connection_lock:
                self.connected_clients.discard(websocket)
                current_count = len(self.connected_clients)

            print(f"客户端已移除: {client_info} (当前连接数: {current_count}/{self.max_connections})")

            # 通知其他客户端有设备断开连接
            await self.broadcast_message({
                "type": "system",
                "sender": "系统",
                "content": f"一个设备已断开连接。当前连接数: {current_count}/{self.max_connections}",
                "timestamp": datetime.datetime.now().isoformat(),
                "is_system_message": True,  # 新增标记
                "message_source": "system"  # 新增标记
            }, exclude=websocket)

    async def broadcast_message(self, message, exclude=None):
        """向所有连接的客户端广播消息，可选择排除某个客户端"""
        disconnected_clients = set()

        async with self.connection_lock:
            clients_to_send = self.connected_clients.copy()

        for client in clients_to_send:
            if exclude is not None and client == exclude:
                continue

            try:
                await client.send(json.dumps(message))
            except Exception as e:
                print(f"向客户端 {client.remote_address} 发送消息失败: {e}")
                disconnected_clients.add(client)

        # 移除断开的连接
        if disconnected_clients:
            async with self.connection_lock:
                self.connected_clients -= disconnected_clients

    def start_file_server(self):
        """启动文件服务器 (HTTPS)"""
        # 保存当前目录
        original_dir = os.getcwd()

        try:
            # 切换到text_share目录
            text_share_dir = self.base_dir / 'text_share'
            os.chdir(text_share_dir)

            class CustomHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
                def __init__(self, *args, **kwargs):
                    self.server_instance = kwargs.pop('server_instance', None)
                    super().__init__(*args, **kwargs)

                def end_headers(self):
                    # 添加CORS头部
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                    self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                    super().end_headers()

                def do_GET(self):
                    if self.path == '/api/qrcode':
                        self.handle_qrcode_api()
                    else:
                        super().do_GET()

                def handle_qrcode_api(self):
                    """处理二维码API请求"""
                    try:
                        # 获取服务器实例
                        server_instance = self.server_instance

                        # 构建连接URL
                        host_ip = server_instance.local_ips[0] if server_instance.local_ips else 'localhost'
                        connection_url = f"https://{host_ip}:8080/chatroom.html"

                        # 生成连接信息
                        connection_info = server_instance.generate_connection_info(connection_url)

                        response_data = {
                            "status": "success",
                            "connection_info": connection_info,
                            "sender_url": connection_url,
                            "local_ips": server_instance.local_ips
                        }

                        # 发送JSON响应
                        self.send_response(200)
                        self.send_header('Content-type', 'application/json')
                        self.end_headers()
                        self.wfile.write(json.dumps(response_data, ensure_ascii=False).encode('utf-8'))

                    except Exception as e:
                        # 发送错误响应
                        error_response = {
                            "status": "error",
                            "message": str(e)
                        }
                        self.send_response(500)
                        self.send_header('Content-type', 'application/json')
                        self.end_headers()
                        self.wfile.write(json.dumps(error_response).encode('utf-8'))

            # 创建HTTPS服务器
            httpd = socketserver.TCPServer(("", 8080),
                                           lambda *args, **kwargs: CustomHTTPRequestHandler(*args, server_instance=self,
                                                                                            **kwargs))

            # 配置SSL
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(self.base_dir / 'server.crt', self.base_dir / 'server.key')
            httpd.socket = context.wrap_socket(httpd.socket, server_side=True)

            print("HTTPS文件服务器启动在端口8080")
            for ip in self.local_ips:
                print(f"  访问地址: https://{ip}:8080/chatroom.html")

            httpd.serve_forever()

        except Exception as e:
            print(f"启动HTTPS服务器失败: {e}")
        finally:
            # 恢复原始目录
            os.chdir(original_dir)

    async def start_websocket_server(self):
        """启动WebSocket服务器 (WSS)"""
        try:
            # 配置SSL上下文
            ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_context.load_cert_chain(self.base_dir / 'server.crt', self.base_dir / 'server.key')

            print("WebSocket服务器启动在端口8081")
            for ip in self.local_ips:
                print(f"  WebSocket地址: wss://{ip}:8081")

            # 启动WebSocket服务器
            async with websockets.serve(
                    self.handle_websocket,
                    "0.0.0.0",
                    8081,
                    ssl=ssl_context,
                    ping_interval=30,
                    ping_timeout=10,
                    close_timeout=10
            ):
                print("WebSocket服务器已启动，等待连接...")
                await asyncio.Future()  # 保持服务器运行

        except Exception as e:
            print(f"启动WebSocket服务器失败: {e}")

    def run(self):
        """运行服务器"""
        print("=" * 60)
        print("文本分享服务器启动中...")
        print("=" * 60)

        http_thread = threading.Thread(target=self.start_file_server, daemon=True)
        http_thread.start()

        try:
            asyncio.run(self.start_websocket_server())
        except KeyboardInterrupt:
            print("\n服务器已停止")
        except Exception as e:
            print(f"服务器运行错误: {e}")


if __name__ == "__main__":
    print("=" * 60)
    print("当前配置:")
    print(f"  最大连接数: {MAX_CONNECTIONS}")
    print("=" * 60)

    server = TextShareServer()
    server.run()
