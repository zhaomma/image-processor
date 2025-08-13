# 标准库导入
import os
import glob
import sys
import time
import random
import argparse
import threading
import queue
import subprocess

# 第三方库导入
# PIL库会在依赖检查后导入

def check_and_install_dependencies():
    """检查并安装必要的依赖库"""
    # 打印当前Python解释器路径
    print(f"当前使用的Python解释器: {sys.executable}")
    
    required_libraries = [
        ('PIL', 'Pillow')  # PIL是Pillow库的一部分
    ]

    for import_name, package_name in required_libraries:
        try:
            # 不仅仅检查导入包，还要检查具体模块
            if import_name == 'PIL':
                __import__('PIL.Image')
                print(f"库 {import_name} 已安装且可以导入Image模块。")
                # 打印已安装的PIL版本
                try:
                    import PIL
                    print(f"PIL版本: {PIL.__version__}")
                except:
                    pass
            else:
                __import__(import_name)
                print(f"库 {import_name} 已安装。")
        except ImportError:
            print(f"库 {import_name} 未安装或无法导入必要模块，正在尝试安装...")
            try:
                subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--upgrade', package_name])
                print(f"库 {import_name} 安装成功。")
            except Exception as e:
                print(f"安装库 {import_name} 失败: {str(e)}")
                print(f"请手动安装所需库: {sys.executable} -m pip install {package_name}")
                sys.exit(1)

# 检查并安装依赖
check_and_install_dependencies()

# 安装完成后再次检查并导入必要的库
try:
    from PIL import Image
    # 尝试导入ImageResampling，如果失败则使用旧版本的Image.ANTIALIAS
    # 尝试多种方式导入采样方法，兼容不同Pillow版本
    try:
        # 尝试Pillow 10.x+的方式
        from PIL import ImageResampling
        print("成功导入PIL库和ImageResampling模块")
        RESAMPLING_METHOD = ImageResampling.LANCZOS
    except ImportError:
        try:
            # 尝试旧版本的ANTIALIAS
            print("无法导入ImageResampling模块，尝试使用旧版本的Image.ANTIALIAS")
            RESAMPLING_METHOD = Image.ANTIALIAS
        except AttributeError:
            # Pillow 11.x版本中ANTIALIAS也被移除，使用新的替代常量
            print("无法使用Image.ANTIALIAS，尝试使用PIL.Image.LANCZOS")
            RESAMPLING_METHOD = Image.LANCZOS
    print("成功导入PIL库和必要模块")
except ImportError as e:
    print(f"安装后导入PIL库失败: {str(e)}")
    print("这可能是由于Python环境问题或Pillow安装不完整。")
    # 打印Python模块搜索路径，帮助诊断问题
    print("Python模块搜索路径:")
    for path in sys.path:
        print(f"  {path}")
    print("请尝试以下解决方案:")
    print(f"1. 手动安装特定版本的Pillow: {sys.executable} -m pip install Pillow==10.0.0")
    print(f"2. 检查是否有多个Python版本共存导致的冲突")
    sys.exit(1)

# 配置参数
MAX_WIDTH = 1920
MAX_HEIGHT = 1600
MAX_SIZE_KB = 1000
MAX_WORKERS = 1  # 最大并发处理数
QUALITY = 80  # WebP质量
RETRY_LIMIT = 3  # 最大重试次数
# 当目标文件已存在时的处理方式: 'rename'（重命名为无重名文件）或 'replace'（删除原文件并替换）
EXISTING_FILE_HANDLING = 'rename'
# 临时文件词缀，用于区分处理中的文件和最终文件
TEMP_FILE_SUFFIX = '_processing'

# 创建任务队列
task_queue = queue.Queue()
lock = threading.Lock()  # 用于保护文件操作

class ImageProcessor:
    def __init__(self):
        self.processed_count = 0
        self.skipped_count = 0
        self.failed_count = 0

    def process_image(self, file_path):
        """处理单个图片文件"""
        global QUALITY  # 在函数开始时声明全局变量
        retry_count = 0
        while retry_count < RETRY_LIMIT:
            try:
                # 检查文件是否存在
                if not os.path.exists(file_path):
                    with lock:
                        self.failed_count += 1
                    print(f"文件不存在: {file_path}")
                    return False

                # 获取文件大小
                file_size_kb = os.path.getsize(file_path) / 1024

                # 打开图片
                with Image.open(file_path) as img:
                    width, height = img.size
                    format = img.format.lower()

                    # 检查是否需要处理
                    need_process = width > MAX_WIDTH or height > MAX_HEIGHT or file_size_kb > MAX_SIZE_KB
                    if not need_process:
                        with lock:
                            self.skipped_count += 1
                        print(f"无需处理: {file_path}")
                        return True

                    print(f"处理文件: {file_path} (尺寸: {width}x{height}, 大小: {file_size_kb:.2f}KB)")

                    # 计算新尺寸，保持纵横比
                    if width > MAX_WIDTH or height > MAX_HEIGHT:
                        ratio = min(MAX_WIDTH / width, MAX_HEIGHT / height)
                        new_width = int(width * ratio)
                        new_height = int(height * ratio)
                        img = img.resize((new_width, new_height), RESAMPLING_METHOD)

                    # 保存为webp格式（使用临时文件词缀）
                    temp_path = file_path + TEMP_FILE_SUFFIX + '.webp'
                    img.save(temp_path, 'webp', quality=QUALITY)

                    # 检查新文件大小
                    new_size_kb = os.path.getsize(temp_path) / 1024
                    if new_size_kb > MAX_SIZE_KB:
                        # 如果仍然太大，降低质量重试
                        retry_count += 1
                        print(f"处理后仍太大 ({new_size_kb:.2f}KB)，重试中... ({retry_count}/{RETRY_LIMIT})\n")
                        os.remove(temp_path)
                        # 每次重试降低5%的质量
                        QUALITY = max(50, QUALITY - 5)
                        continue

                    # 构建带webp扩展名的新路径
                    base_name = os.path.splitext(file_path)[0]
                    webp_path = base_name + '.webp'

                    # 处理目标文件已存在的情况
                    if os.path.exists(webp_path):
                        if EXISTING_FILE_HANDLING == 'replace':
                            # 删除原文件并替换
                            os.remove(webp_path)
                        else:
                            # 重命名为无重名文件
                            # 生成唯一文件名的策略: 使用时间戳+随机数
                            timestamp = int(time.time())
                            random_suffix = random.randint(1000, 9999)
                            unique_suffix = f'{timestamp}_{random_suffix}'
                            webp_path = f'{base_name}_{unique_suffix}.webp'

                            # 双重保险: 确保生成的文件名确实不存在
                            while os.path.exists(webp_path):
                                random_suffix = random.randint(1000, 9999)
                                unique_suffix = f'{timestamp}_{random_suffix}'
                                webp_path = f'{base_name}_{unique_suffix}.webp'

                    # 替换原文件
                    os.remove(file_path)
                    os.rename(temp_path, webp_path)

                    file_path = webp_path  # 更新文件路径以便后续输出正确

                    with lock:
                        self.processed_count += 1
                    print(f"处理完成: {file_path} (新尺寸: {new_width}x{new_height}, 新大小: {new_size_kb:.2f}KB)")
                    return True

            except Exception as e:
                retry_count += 1
                print(f"处理出错: {file_path}, 错误: {str(e)}, 重试中... ({retry_count}/{RETRY_LIMIT})")
                time.sleep(1)  # 短暂延迟后重试

        # 达到重试上限
        with lock:
            self.failed_count += 1
        print(f"处理失败: {file_path} (达到重试上限)")
        return False

    def worker(self):
        """工作线程函数"""
        while True:
            file_path = task_queue.get()
            if file_path is None:  # 终止信号
                break
            self.process_image(file_path)
            task_queue.task_done()

    def process_directory(self, dir_path):
        """处理目录及其子目录中的图片文件"""
        # 支持的图片格式（大小写不敏感）
        image_extensions = ['.jpg', '.jpeg', '.png', '.bmp', '.gif', '.tiff', '.webp', '.svg', '.ico']

        # 收集所有图片文件
        image_files = []
        for root, _, files in os.walk(dir_path):
            for file in files:
                # 检查文件扩展名是否匹配（大小写不敏感）
                if any(file.lower().endswith(ext.lower()) for ext in image_extensions):
                    image_files.append(os.path.join(root, file))

        print(f"找到 {len(image_files)} 个图片文件")
        # 打印前5个文件路径（用于调试）
        if image_files:
            print("前5个文件路径示例:")
            for file_path in image_files[:5]:
                print(f"  - {file_path}")

        # 创建工作线程
        workers = []
        for _ in range(MAX_WORKERS):
            t = threading.Thread(target=self.worker)
            t.start()
            workers.append(t)

        # 添加任务到队列
        for file_path in image_files:
            task_queue.put(file_path)

        # 等待队列处理完成
        task_queue.join()

        # 发送终止信号给所有工作线程
        for _ in range(MAX_WORKERS):
            task_queue.put(None)

        # 等待所有工作线程完成
        for t in workers:
            t.join()

        print(f"处理完成: 成功 {self.processed_count} 个, 跳过 {self.skipped_count} 个, 失败 {self.failed_count} 个")

if __name__ == "__main__":
    import argparse
    import sys
    import os

    while True:
        try:
            # 创建参数解析器
            parser = argparse.ArgumentParser(description='图片处理工具')
            parser.add_argument('directory', nargs='?', help='要处理的目录路径')
            args = parser.parse_args()

            # 如果没有提供目录参数，提示用户输入
            if not args.directory:
                args.directory = input("请输入要处理的图片目录路径: ")
                # 移除路径两端的引号（如果有）
                args.directory = args.directory.strip('\"\\'')
            else:
                # 如果通过命令行参数提供了目录，处理完后退出循环
                single_run = True
                # 移除路径两端的引号（如果有）
                args.directory = args.directory.strip('\"\\'')

            # 确保路径格式正确（处理Windows路径中的反斜杠）
            args.directory = os.path.normpath(args.directory)

            # 确保目录存在
            if not os.path.exists(args.directory):
                print(f"错误: 目录 '{args.directory}' 不存在。")
                # 清除命令行参数，以便下次循环可以重新输入
                args.directory = None
                continue

            # 运行处理
            processor = ImageProcessor()
            processor.process_directory(args.directory)
            print("处理完成！")

            # 如果是通过命令行参数运行的，处理完后退出
            if 'single_run' in locals() and single_run:
                break

            # 询问用户是否继续
            choice = input("是否继续处理其他目录？(y/n): ")
            if choice.lower() != 'y':
                break

            # 清除命令行参数，以便下次循环可以重新输入
            args.directory = None

        except Exception as e:
            print(f"发生错误: {str(e)}")
            # 询问用户是否继续
            choice = input("是否继续处理其他目录？(y/n): ")
            if choice.lower() != 'y':
                break

    # 程序结束
    print("感谢使用图片处理工具！")
    input("按回车键退出...")

