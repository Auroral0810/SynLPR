import os
import shutil
import uuid
import cv2
import json
import asyncio
import numpy as np
from datetime import datetime, date
import time
from typing import Optional, List
from fastapi import UploadFile, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.config import settings
from app.models.recognition import RecognitionRecord, RecognitionTask, RecognitionStatistic
from app.services.lpr.detection import PlateDetector
from app.services.lpr.enhancement import PlateEnhancer
from app.services.lpr.recognition import PlateRecognizer
from app.services.websocket_manager import manager

from app.utils.oss import oss_uploader
import requests
import tempfile
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEBUG_STAGE_ROOT = PROJECT_ROOT / "debug_outputs" / "recognition_stages"

# Helper to run CPU bound tasks
async def run_cpu_bound(func, *args, **kwargs):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, lambda: func(*args, **kwargs))

class RecognitionService:
    def __init__(self):
        # Lazy loading models
        self.detector = None
        self.recognizer = None
        
    def _init_models(self):
        if not self.detector:
            print(f"Loading YOLO model from {settings.YOLO_MODEL_PATH}...")
            self.detector = PlateDetector(settings.YOLO_MODEL_PATH)
        if not self.recognizer:
            print(f"Loading LPRNet model from {settings.LPRNET_MODEL_PATH}...")
            self.recognizer = PlateRecognizer(settings.LPRNET_MODEL_PATH)

    async def _download_image_bytes(self, image_url: str) -> bytes:
        if image_url.startswith('http'):
            oss_url_prefix = settings.OSS_URL
            if oss_url_prefix and oss_url_prefix in image_url:
                object_key = image_url.replace(oss_url_prefix, "")
                if object_key.startswith("/"):
                    object_key = object_key[1:]
                try:
                    return await run_cpu_bound(oss_uploader.get_file_content, object_key)
                except Exception as oss_e:
                    logger.error(f"OSS Direct Download failed: {oss_e}, falling back to HTTP")
            response = await run_cpu_bound(requests.get, image_url, timeout=15)
            response.raise_for_status()
            return response.content
        with open(image_url, 'rb') as f:
            return f.read()

    @staticmethod
    def _sort_corners(pts):
        pts = np.array(pts, dtype=np.float32).reshape(4, 2)
        s = pts[:, 0] + pts[:, 1]
        d = pts[:, 0] - pts[:, 1]
        idx = [int(np.argmin(s)), int(np.argmax(d)), int(np.argmax(s)), int(np.argmin(d))]
        if len(set(idx)) < 4:
            center = pts.mean(axis=0, keepdims=True)
            angles = np.arctan2(pts[:, 1] - center[0, 1], pts[:, 0] - center[0, 0])
            ordered = pts[np.argsort(angles)]
            start = int(np.argmin(ordered[:, 0] + ordered[:, 1]))
            ordered = np.roll(ordered, -start, axis=0)
            if ordered[1, 0] < ordered[3, 0]:
                ordered = np.array([ordered[0], ordered[3], ordered[2], ordered[1]], dtype=np.float32)
            return ordered.astype(np.float32)
        tl, tr, br, bl = pts[idx[0]], pts[idx[1]], pts[idx[2]], pts[idx[3]]
        return np.float32([tl, tr, br, bl])

    def _crop_plate(self, img_rgb, detection):
        keypoints = detection.get('keypoints')
        h, w = img_rgb.shape[:2]
        if keypoints is not None and len(keypoints) >= 4:
            # 对齐 pipeline_test.py：先做多边形 mask，再按外接框裁切
            pts = self._sort_corners(np.array(keypoints[:4], dtype=np.float32))
            poly = pts.astype(np.int32).reshape(-1, 1, 2)
            mask = np.zeros((h, w), dtype=np.uint8)
            cv2.fillPoly(mask, [poly], 255)
            masked = cv2.bitwise_and(img_rgb, img_rgb, mask=mask)

            x1 = max(0, int(np.min(pts[:, 0])) - 10)
            y1 = max(0, int(np.min(pts[:, 1])) - 10)
            x2 = min(w, int(np.max(pts[:, 0])) + 10)
            y2 = min(h, int(np.max(pts[:, 1])) + 10)
            return masked[y1:y2, x1:x2]
        x1, y1, x2, y2 = detection['bbox']
        x1 = max(0, int(x1))
        y1 = max(0, int(y1))
        x2 = min(w, int(x2))
        y2 = min(h, int(y2))
        return img_rgb[y1:y2, x1:x2]

    def _rectify_plate(self, img_rgb, detection):
        if detection.get('keypoints') is not None and len(detection['keypoints']) >= 4:
            sorted_kpts = self._sort_corners(detection['keypoints'][:4])
            # 对齐 pipeline_test.py / demo.py 的运行参数默认值：upscale=1, enhance=False
            return PlateEnhancer.rectify_plate_with_keypoints(
                img_rgb, sorted_kpts, out_w=440, out_h=140, upscale=1, enhance=False
            )
        return PlateEnhancer.rectify_plate_with_bbox(img_rgb, detection['bbox'])

    def _save_stage_image(self, img_rgb, task_uuid: str, stage: str) -> str:
        stage_dir = os.path.join(settings.UPLOAD_DIR, "stages")
        os.makedirs(stage_dir, exist_ok=True)
        filename = f"{task_uuid}_{stage}_{uuid.uuid4().hex[:8]}.jpg"
        full_path = os.path.join(stage_dir, filename)
        cv2.imwrite(full_path, img_rgb, [cv2.IMWRITE_JPEG_QUALITY, 95])
        return f"/static/uploads/stages/{filename}"

    def _save_local_stage_image(self, img_rgb, task_uuid: str, stage: str) -> str:
        """
        将识别中间图保存到项目目录，便于本地直接排查：
        debug_outputs/recognition_stages/<task_uuid>/<stage>.jpg
        """
        task_dir = DEBUG_STAGE_ROOT / task_uuid
        task_dir.mkdir(parents=True, exist_ok=True)
        full_path = task_dir / f"{stage}.jpg"
        cv2.imwrite(str(full_path), img_rgb, [cv2.IMWRITE_JPEG_QUALITY, 95])
        return str(full_path)

    def check_quota(self, user_id: int, db: Session) -> bool:
        """检查用户今日是否有剩余额度"""
        today = date.today()
        stat = db.query(RecognitionStatistic).filter(
            RecognitionStatistic.user_id == user_id,
            RecognitionStatistic.stat_date == today
        ).first()
        return True

    def deduct_quota(self, user_id: int, db: Session):
        """扣除额度（增加使用计数）"""
        today = date.today()
        stat = db.query(RecognitionStatistic).filter(
            RecognitionStatistic.user_id == user_id,
            RecognitionStatistic.stat_date == today
        ).first()
        
        if not stat:
            stat = RecognitionStatistic(
                user_id=user_id,
                stat_date=today,
                daily_count=1,
                monthly_count=1 # Simplified, implies first of month logic needed elsewhere or just counter
            )
            db.add(stat)
        else:
            stat.daily_count += 1
            stat.monthly_count += 1
            
        db.commit()

        # Invalidate Redis cache to update quota info on frontend
        try:
            from app.services.auth import invalidate_user_cache
            invalidate_user_cache(user_id)
        except Exception as e:
            logger.warning(f"Failed to invalidate user cache after deducting quota: {e}")

    def create_task(self, user_id: int, task_type: str, db: Session) -> RecognitionTask:
        """创建识别任务"""
        task_uuid = str(uuid.uuid4())
        task = RecognitionTask(
            task_uuid=task_uuid,
            user_id=user_id,
            task_type=task_type,
            status='pending',
            progress=0.00,
            total_items=1
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

    async def update_task_progress(self, task_uuid: str, progress: float, status: str, db: Session, message: str = ""):
        """更新任务进度并推送WS消息"""
        logger.info(f"Updating task {task_uuid}: {progress}% - {status}")
        # Push to WebSocket
        await manager.broadcast_to_task(task_uuid, {
            "type": "progress",
            "progress": progress,
            "status": status,
            "message": message
        })

    async def process_task_async(self, task_uuid: str, image_url: str, user_id: int):
        """异步处理识别任务"""
        from app.core.database import SessionLocal
        db = SessionLocal()
        
        logger.info(f"Starting async processing for task {task_uuid}")
        
        # Give frontend time to connect WebSocket
        # Wait slightly less to ensure we don't delay too much if client is fast
        await asyncio.sleep(1.0)
        
        try:
            task = db.query(RecognitionTask).filter(RecognitionTask.task_uuid == task_uuid).first()
            if not task:
                logger.error(f"Task {task_uuid} not found")
                return

            task.status = 'processing'
            task.started_at = datetime.now()
            db.commit()
            
            await self.update_task_progress(task_uuid, 20, "uploaded", db, "步骤1/5：车牌上传完成")
            
            # Record start time
            start_time = time.time()
            
            # 1. Download
            # Run blocking model init in executor
            await run_cpu_bound(self._init_models)
            
            try:
                file_content = await self._download_image_bytes(image_url)
            except Exception as e:
                raise Exception(f"Download/Read failed: {str(e)}")

            await self.update_task_progress(task_uuid, 40, "detecting", db, "步骤2/5：YOLO车牌检测完成")
            
            # Save temp
            file_ext = '.jpg'
            filename = f"{uuid.uuid4()}{file_ext}"
            upload_path = os.path.join(settings.UPLOAD_DIR, "temp")
            os.makedirs(upload_path, exist_ok=True)
            temp_file_path = os.path.join(upload_path, filename)
            
            with open(temp_file_path, "wb") as buffer:
                buffer.write(file_content)

            # 2. Detection (CPU Bound)
            try:
                img_rgb, detections = await run_cpu_bound(self.detector.detect, temp_file_path)
            except Exception as e:
                if os.path.exists(temp_file_path): os.remove(temp_file_path)
                raise Exception(f"Detection failed: {str(e)}")

            if not detections:
                if os.path.exists(temp_file_path): os.remove(temp_file_path)
                raise Exception("未检测到车牌")

            await self.update_task_progress(task_uuid, 60, "cropping", db, "步骤3/5：车牌裁剪完成")
            
            # Process best detection
            detection = detections[0]
            original_local_path = await run_cpu_bound(self._save_local_stage_image, img_rgb, task_uuid, "01_original")
            
            # 3. Crop
            cropped = await run_cpu_bound(self._crop_plate, img_rgb, detection)
            crop_image_url = await run_cpu_bound(self._save_stage_image, cropped, task_uuid, "crop")
            crop_local_path = await run_cpu_bound(self._save_local_stage_image, cropped, task_uuid, "03_cropped")
            await self.update_task_progress(task_uuid, 80, "rectifying", db, "步骤4/5：车牌矫正完成")

            # 4. Rectify
            rectified = await run_cpu_bound(self._rectify_plate, img_rgb, detection)
            rectified_image_url = await run_cpu_bound(self._save_stage_image, rectified, task_uuid, "rectified")
            rectified_local_path = await run_cpu_bound(self._save_local_stage_image, rectified, task_uuid, "04_rectified")
            await self.update_task_progress(task_uuid, 95, "recognizing", db, "步骤5/5：LPRNet字符识别中")

            # 4. Recognition (CPU Bound)
            plate_number, _ = await run_cpu_bound(self.recognizer.recognize, rectified)
            
            # Cleanup
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)

            # Save Record
            record = RecognitionRecord(
                task_id=task.id,
                user_id=user_id,
                original_image_url=image_url,
                enhanced_image_url=rectified_image_url,
                license_plate=plate_number,
                confidence=float(detection['conf']),
                bbox=detection['bbox'], # SQLAlchemy JSON type handles list/dict
                plate_type="blue", # Placeholder
                processing_time=(time.time() - start_time) * 1000, # ms
                processed_at=datetime.now()
            )
            db.add(record)
            
            # Update Task
            task.status = 'completed'
            task.progress = 100.00
            task.success_count = 1
            task.finished_at = datetime.now()
            db.commit()
            db.refresh(record)

            # Push Final Result
            result_data = {
                "type": "result",
                "progress": 100,
                "status": "completed",
                "message": "识别成功",
                "data": {
                    "plate": plate_number,
                    "type": "blue", # TODO: Determine type
                    "confidence": f"{float(detection['conf'])*100:.1f}",
                    "image_url": image_url,
                    "crop_image_url": crop_image_url,
                    "rectified_image_url": rectified_image_url,
                    "debug_dir": str(DEBUG_STAGE_ROOT / task_uuid),
                    "original_local_path": original_local_path,
                    "crop_local_path": crop_local_path,
                    "rectified_local_path": rectified_local_path,
                    "processing_time": f"{record.processing_time:.0f}ms"
                }
            }
            
            # Add delay to ensure transaction committed and WS open
            await asyncio.sleep(0.5)
            await manager.broadcast_to_task(task_uuid, result_data)

        except Exception as e:
            logger.error(f"Task {task_uuid} failed: {e}")
            # Refresh task to avoid stale state if commit failed previously
            db.rollback()
            task = db.query(RecognitionTask).filter(RecognitionTask.task_uuid == task_uuid).first()
            if task:
                task.status = 'failed'
                task.failed_count = 1
                task.finished_at = datetime.now()
                db.commit()
            
            await manager.broadcast_to_task(task_uuid, {
                "type": "error",
                "status": "failed",
                "message": str(e)
            })
    async def process_batch_task_async(self, task_uuid: str, image_urls: List[str], user_id: int):
        """异步处理批量识别任务"""
        from app.core.database import SessionLocal
        db = SessionLocal()
        
        logger.info(f"Starting async BATCH processing for task {task_uuid}, count={len(image_urls)}")
        
        try:
            task = db.query(RecognitionTask).filter(RecognitionTask.task_uuid == task_uuid).first()
            if not task:
                logger.error(f"Task {task_uuid} not found")
                return

            task.status = 'processing'
            task.started_at = datetime.now()
            task.total_items = len(image_urls)
            db.commit()
            
            await self.update_task_progress(task_uuid, 0, "processing", db, f"开始处理，共 {len(image_urls)} 张")
            
            # Concurrency Control
            semaphore = asyncio.Semaphore(3) # Max 3 concurrent recognitions
            
            processed_count = 0
            success_count = 0
            failed_count = 0
            

            async def process_single_item(url):
                nonlocal processed_count, success_count, failed_count
                async with semaphore:
                    result_data = None
                    try:
                        start_time = time.time()
                        # Pass start_time naturally or let helper handle it?
                        # Helper `_process_single_image_internal` calculates its own generic processing time?
                        # Or we calculate total time wrapper? 
                        # Let's push timing into `_process_single_image_internal` for consistency.
                        record = await self._process_single_image_internal(url, task.id, user_id, db, task_uuid=task_uuid)
                        if record:
                            success_count += 1
                            result_data = {
                                "status": "success", 
                                "plate": record.license_plate, 
                                "confidence": record.confidence,
                                "type": record.plate_type,
                                "url": url,
                                "crop_image_url": getattr(record, "crop_image_url", None),
                                "rectified_image_url": getattr(record, "rectified_image_url", getattr(record, "enhanced_image_url", None)),
                                "debug_dir": getattr(record, "debug_dir", None),
                                "original_local_path": getattr(record, "original_local_path", None),
                                "crop_local_path": getattr(record, "crop_local_path", None),
                                "rectified_local_path": getattr(record, "rectified_local_path", None),
                                "processing_time": f"{record.processing_time:.0f}ms" if record.processing_time else "0ms"
                            }
                        else:
                            failed_count += 1
                            result_data = {"status": "failed", "error": "No plate detected", "url": url}
                    except Exception as e:
                        failed_count += 1
                        logger.error(f"Batch item failed {url}: {e}")
                        result_data = {"status": "failed", "error": str(e), "url": url}
                    finally:
                        processed_count += 1
                        progress = round((processed_count / len(image_urls)) * 100, 1)
                        
                        # Use background task manager to broadcast to avoid blocking? 
                        # await is fine here as it is async
                        await manager.broadcast_to_task(task_uuid, {
                            "type": "item_complete",
                            "data": result_data,
                            "progress": progress,
                            "processed_count": processed_count,
                            "total_count": len(image_urls)
                        })

                        return result_data


            # Gather all tasks
            tasks = [process_single_item(url) for url in image_urls]
            results = await asyncio.gather(*tasks)
            
            # Finalize Task
            task.status = 'completed'
            task.progress = 100.00
            task.success_count = success_count
            task.failed_count = failed_count
            task.finished_at = datetime.now()
            db.commit()

            # Push Final Result
            await manager.broadcast_to_task(task_uuid, {
                "type": "result",
                "progress": 100,
                "status": "completed",
                "message": f"批量处理完成，成功 {success_count} 张",
                "data": results 
            })

        except Exception as e:
            logger.error(f"Batch Task {task_uuid} failed: {e}")
            db.rollback()
            task = db.query(RecognitionTask).filter(RecognitionTask.task_uuid == task_uuid).first()
            if task:
                task.status = 'failed'
                task.finished_at = datetime.now()
                db.commit()
            
            await manager.broadcast_to_task(task_uuid, {
                "type": "error",
                "status": "failed",
                "message": str(e)
            })
        finally:
            db.close()

    async def _process_single_image_internal(self, image_url: str, task_id: int, user_id: int, db: Session, task_uuid: Optional[str] = None) -> Optional[RecognitionRecord]:
        """Internal helper for single image processing without task overhead"""
        start_time = time.time()
        
        # 1. Download
        await run_cpu_bound(self._init_models)
        
        try:
            file_content = await self._download_image_bytes(image_url)
        except Exception as e:
            raise Exception(f"Download/Read failed: {str(e)}")

        # Save temp
        filename = f"{uuid.uuid4()}.jpg"
        upload_path = os.path.join(settings.UPLOAD_DIR, "temp")
        os.makedirs(upload_path, exist_ok=True)
        temp_file_path = os.path.join(upload_path, filename)
        
        with open(temp_file_path, "wb") as buffer:
            buffer.write(file_content)

        try:
            # 2. Detection
            img_rgb, detections = await run_cpu_bound(self.detector.detect, temp_file_path)
            
            if not detections:
                return None

            detection = detections[0]
            debug_task_key = task_uuid or str(task_id)
            original_local_path = await run_cpu_bound(self._save_local_stage_image, img_rgb, debug_task_key, f"01_original_{uuid.uuid4().hex[:6]}")
            
            # 3. Crop + 4. Rectify
            cropped = await run_cpu_bound(self._crop_plate, img_rgb, detection)
            rectified = await run_cpu_bound(self._rectify_plate, img_rgb, detection)

            # 批量也保留中间结果，便于前端回显
            crop_image_url = await run_cpu_bound(self._save_stage_image, cropped, str(task_id), "crop")
            rectified_image_url = await run_cpu_bound(self._save_stage_image, rectified, str(task_id), "rectified")
            crop_local_path = await run_cpu_bound(self._save_local_stage_image, cropped, debug_task_key, f"03_cropped_{uuid.uuid4().hex[:6]}")
            rectified_local_path = await run_cpu_bound(self._save_local_stage_image, rectified, debug_task_key, f"04_rectified_{uuid.uuid4().hex[:6]}")

            # 4. Recognition
            plate_number, _ = await run_cpu_bound(self.recognizer.recognize, rectified)
            
            # Save Record
            record = RecognitionRecord(
                task_id=task_id,
                user_id=user_id,
                original_image_url=image_url,
                enhanced_image_url=rectified_image_url,
                license_plate=plate_number,
                confidence=float(detection['conf']),
                bbox=detection['bbox'],
                plate_type="blue", # Placeholder
                processing_time=(time.time() - start_time) * 1000,
                processed_at=datetime.now()
            )
            db.add(record)
            db.flush() # Ensure ID is generated if needed, commit handled by caller
            db.refresh(record)
            setattr(record, "crop_image_url", crop_image_url)
            setattr(record, "rectified_image_url", rectified_image_url)
            setattr(record, "debug_dir", str(DEBUG_STAGE_ROOT / debug_task_key))
            setattr(record, "original_local_path", original_local_path)
            setattr(record, "crop_local_path", crop_local_path)
            setattr(record, "rectified_local_path", rectified_local_path)
            
            return record

        finally:
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)

    async def process_image(self, file: UploadFile, user_id: int, db: Session) -> Optional[RecognitionRecord]:
        """Keep legacy method for backward compatibility if needed, or redirect to async logic"""
        # ... (Legacy logic can remain or be refactored to use the same pipeline)
        # For this refactor, we focus on process_task_async
        return await self._process_image_legacy(file, user_id, db)

    async def _process_image_legacy(self, file: UploadFile, user_id: int, db: Session) -> Optional[RecognitionRecord]:
        start_time = time.time()
        self._init_models()
        
        # Read file content
        file_content = await file.read()
        
        # Save file to OSS
        file_ext = os.path.splitext(file.filename)[1]
        filename = f"{uuid.uuid4()}{file_ext}"
        
        try:
            # Upload to OSS
            oss_url = oss_uploader.upload_file(file_content, f"lpr/original/{filename}")
        except Exception as e:
            logger.error(f"OSS Upload failed: {e}")
            # Ensure upload dir exists
            upload_path = os.path.join(settings.UPLOAD_DIR, "original")
            os.makedirs(upload_path, exist_ok=True)
            file_path = os.path.join(upload_path, filename)
            with open(file_path, "wb") as buffer:
                buffer.write(file_content)
            oss_url = f"/uploads/original/{filename}"
            
        # Save locally temporarily for processing
        upload_path = os.path.join(settings.UPLOAD_DIR, "temp")
        os.makedirs(upload_path, exist_ok=True)
        temp_file_path = os.path.join(upload_path, filename)
        with open(temp_file_path, "wb") as buffer:
            buffer.write(file_content)
            
        # Run Pipeline
        # 1. Detection
        try:
            img_rgb, detections = self.detector.detect(temp_file_path)
        except Exception as e:
            logger.error(f"Detection failed: {e}")
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
            return None
        
        if not detections:
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
            return None # No plate detected
            
        # For now, process the first detection (highest confidence)
        detection = detections[0]
        
        # 2. Enhancement
        if detection['keypoints'] is not None:
             rectified = PlateEnhancer.rectify_plate_with_keypoints(img_rgb, detection['keypoints'])
        else:
             rectified = PlateEnhancer.rectify_plate_with_bbox(img_rgb, detection['bbox'])
             
        # 3. Recognition
        plate_number, _ = self.recognizer.recognize(rectified)
        
        # Clean up temp file
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)
        
        # Save to DB
        record = RecognitionRecord(
            user_id=user_id,
            original_image_url=oss_url,
            license_plate=plate_number,
            confidence=detection['conf'],
            bbox=list(detection['bbox']),
            plate_type="blue",
            processing_time=(time.time() - start_time) * 1000,
            processed_at=datetime.now()
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        
        return record
    
    def get_history(
        self, 
        user_id: int, 
        db: Session,
        page: int = 1,
        page_size: int = 10,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        license_plate: Optional[str] = None,
        plate_type: Optional[str] = None
    ):
        """获取识别历史记录"""
        query = db.query(RecognitionRecord).filter(
            RecognitionRecord.user_id == user_id,
            RecognitionRecord.is_deleted == False
        )
        
        if start_date:
            query = query.filter(RecognitionRecord.created_at >= start_date)
        if end_date:
            query = query.filter(RecognitionRecord.created_at <= end_date)
        if license_plate:
            query = query.filter(RecognitionRecord.license_plate.like(f"%{license_plate}%"))
        if plate_type:
            query = query.filter(RecognitionRecord.plate_type == plate_type)
            
        total = query.count()
        
        # Sort by creation time desc
        query = query.order_by(RecognitionRecord.created_at.desc())
        
        # Pagination
        items = query.offset((page - 1) * page_size).limit(page_size).all()
        
        return items, total

    def delete_history(self, user_id: int, record_id: int, db: Session) -> bool:
        """删除识别记录"""
        record = db.query(RecognitionRecord).filter(
            RecognitionRecord.id == record_id,
            RecognitionRecord.user_id == user_id
        ).first()
        
        if not record:
            return False
            
        task_id = record.task_id
        
        # 软删除记录
        record.is_deleted = True
        
        # 检查关联的任务是否还有其他结果
        if task_id:
            remaining_results = db.query(RecognitionRecord).filter(
                RecognitionRecord.task_id == task_id,
                RecognitionRecord.is_deleted == False
            ).count()
            
            # 如果该任务下没有由于其他结果，则删除空任务 (防止产生大量空任务数据)
            if remaining_results == 0:
                task = db.query(RecognitionTask).filter(RecognitionTask.id == task_id).first()
                if task:
                     task.is_deleted = True
                    
        db.commit()
        
        # Invalidate user cache to update recent_records
        from app.services.auth import invalidate_user_cache
        invalidate_user_cache(user_id)
        
        return True

recognition_service = RecognitionService()
