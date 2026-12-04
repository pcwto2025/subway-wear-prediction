"""
预测服务层
"""
from typing import List, Optional, Tuple
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from math import isfinite
from datetime import date, datetime, timedelta
from app.models.prediction import WearPrediction as WearPredictionModel, WearTrendData as WearTrendDataModel, PredictionResult as PredictionResultModel, WheelsetStatistics as WheelsetStatisticsModel
from app.models.vehicle import Vehicle
from app.schemas.prediction import WearPredictionCreate, WearPredictionUpdate, WearTrendDataCreate, PredictionResultCreate, PredictionResultUpdate


class VehicleNotFound(ValueError):
    pass


class PredictionInputError(ValueError):
    pass


class PredictionService:
    """预测服务类"""

    @staticmethod
    async def create_wear_prediction(db: AsyncSession, prediction_data: WearPredictionCreate) -> WearPredictionModel:
        """创建磨耗预测"""
        prediction = WearPredictionModel(**prediction_data.model_dump())
        db.add(prediction)
        await db.flush()
        await db.refresh(prediction)
        return prediction

    @staticmethod
    async def get_wear_predictions_by_vehicle(db: AsyncSession, vehicle_id: UUID) -> List[WearPredictionModel]:
        """根据车辆ID获取磨耗预测"""
        result = await db.execute(
            select(WearPredictionModel).where(WearPredictionModel.vehicle_id == vehicle_id)
        )
        return result.scalars().all()

    @staticmethod
    async def get_latest_predictions_by_vehicle(db: AsyncSession, vehicle_id: UUID, limit: int = 10) -> List[WearPredictionModel]:
        """获取车辆最新的磨耗预测"""
        result = await db.execute(
            select(WearPredictionModel)
            .where(WearPredictionModel.vehicle_id == vehicle_id)
            .order_by(WearPredictionModel.created_at.desc())
            .limit(limit)
        )
        return result.scalars().all()

    @staticmethod
    async def create_wear_trend_data(db: AsyncSession, trend_data: WearTrendDataCreate) -> WearTrendDataModel:
        """创建磨耗趋势数据"""
        trend = WearTrendDataModel(**trend_data.dict())
        db.add(trend)
        await db.commit()
        await db.refresh(trend)
        return trend

    @staticmethod
    async def get_wear_trend_data(db: AsyncSession, vehicle_id: UUID, component_type: str, days: int = 90) -> List[WearTrendDataModel]:
        """获取磨耗趋势数据"""
        from_date = date.today() - timedelta(days=days)
        result = await db.execute(
            select(WearTrendDataModel)
            .where(
                and_(
                    WearTrendDataModel.vehicle_id == vehicle_id,
                    WearTrendDataModel.component_type == component_type,
                    WearTrendDataModel.date >= from_date
                )
            )
            .order_by(WearTrendDataModel.date)
        )
        return result.scalars().all()

    @staticmethod
    async def create_prediction_result(db: AsyncSession, result_data: PredictionResultCreate) -> PredictionResultModel:
        """创建预测结果"""
        result = PredictionResultModel(**result_data.model_dump())
        db.add(result)
        await db.flush()
        await db.refresh(result)
        return result

    @staticmethod
    async def get_prediction_result_by_vehicle(db: AsyncSession, vehicle_id: UUID) -> Optional[PredictionResultModel]:
        """根据车辆ID获取最新的预测结果"""
        result = await db.execute(
            select(PredictionResultModel)
            .where(PredictionResultModel.vehicle_id == vehicle_id)
            .order_by(PredictionResultModel.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def calculate_prediction(
        db: AsyncSession, 
        vehicle_id: str, 
        prediction_horizon_days: int = 180,
        daily_mileage_km: float = 50.0
    ) -> Tuple[List[WearPredictionModel], str, Optional[float], List[dict]]:
        """
        计算磨耗预测
        返回: (预测列表, 风险等级, 整体置信度, 维护建议)
        """
        try:
            lookup = Vehicle.id == UUID(vehicle_id)
        except ValueError:
            lookup = Vehicle.vehicle_code == vehicle_id
        vehicle = (await db.execute(select(Vehicle).where(lookup))).scalar_one_or_none()
        if vehicle is None:
            raise VehicleNotFound(f"Unknown vehicle: {vehicle_id}")
        uuid_vehicle_id = vehicle.id

        # 查询车辆的轮对统计信息（上次镟修时间等）
        wheelset_stats_result = await db.execute(
            select(WheelsetStatisticsModel)
            .where(WheelsetStatisticsModel.vehicle_id == uuid_vehicle_id)
            .order_by(WheelsetStatisticsModel.inspection_date.desc(), WheelsetStatisticsModel.created_at.desc(), WheelsetStatisticsModel.id.desc())
            .limit(1)
        )
        wheelset_stats = wheelset_stats_result.scalars().first()
        
        if wheelset_stats is None or not isfinite(wheelset_stats.current_diameter) or wheelset_stats.current_diameter <= 0:
            raise PredictionInputError("A measured wheel diameter is required")
        current_mileage = vehicle.total_mileage
        if current_mileage is None or not isfinite(current_mileage) or current_mileage < 0:
            raise PredictionInputError("A valid vehicle mileage is required")

        # 基础磨耗值
        base_wear_values = {
            "wheelset": wheelset_stats.current_diameter,
            "brake_pad": 30.0,
            "pantograph": 10.0
        }
        
        predictions = []
        components = ["wheelset", "brake_pad", "pantograph"]
        
        for i, component in enumerate(components):
            # 基于组件类型和车辆历史的预测值
            current_wear = base_wear_values[component]
            
            # 根据上次镟修时间调整预测（仅对轮对有效）
            rewheeling_factor = 1.0
            last_rewheeling_date = None
            next_rewheeling_mileage = None
            
            if component == "wheelset":
                last_rewheeling_date = wheelset_stats.last_rewheeling_date
                next_rewheeling_mileage = wheelset_stats.next_rewheeling_mileage
                
                # 如果接近上次镟修时间，调整磨耗率
                if last_rewheeling_date:
                    days_since_rewheeling = (date.today() - last_rewheeling_date).days
                    if 0 <= days_since_rewheeling < 30:  # 镟修后30天内
                        rewheeling_factor = 0.8  # 磨耗率降低

            # 基础磨耗率计算
            base_wear_rate = 0.05 + (i * 0.1)  # 基础磨耗率
            # 根据里程和时间调整磨耗率
            mileage_factor = current_mileage / 100000.0  # 基于总里程的因子
            wear_rate = base_wear_rate * rewheeling_factor * (1 + mileage_factor * 0.1)
            
            # 计算剩余寿命
            if component == "brake_pad":
                min_threshold = 5.0  # 制动片最小厚度
            elif component == "pantograph":
                min_threshold = 3.0  # 受电弓最小厚度
            else:  # wheelset
                min_threshold = 840.0  # 轮径最小值(mm) - 假设当前值为直径
            
            # Legacy demonstration scenario: all three inputs are remaining dimensions.
            remaining_life_mileage = max(0.0, current_wear - min_threshold) * 10000 / wear_rate
            days_to_limit = remaining_life_mileage / daily_mileage_km
            if days_to_limit > (date.max - date.today()).days:
                raise PredictionInputError("Estimated life exceeds the supported calendar range")
            remaining_life_days = int(days_to_limit)
            replacement_date = date.today() + timedelta(days=remaining_life_days)
            predicted_wear = current_wear - wear_rate * prediction_horizon_days * daily_mileage_km / 10000

            if not isfinite(predicted_wear) or predicted_wear < 0:
                raise PredictionInputError("Forecast extends beyond the supported physical dimension")

            # 创建预测记录
            prediction_data = WearPredictionCreate(
                vehicle_id=uuid_vehicle_id,
                component_type=component,
                component_position=wheelset_stats.wheelset_position if component == "wheelset" else f"{'前' if i % 2 == 0 else '后'}{'左' if i // 2 == 0 else '右'}",
                current_wear=round(current_wear, 2),
                predicted_wear=round(predicted_wear, 2),
                wear_rate=round(wear_rate, 4),
                remaining_life_days=remaining_life_days,
                remaining_life_mileage=round(remaining_life_mileage, 2),
                replacement_date=replacement_date,
                confidence_score=None,
                prediction_horizon_days=prediction_horizon_days,
                last_rewheeling_date=last_rewheeling_date,
                current_mileage=current_mileage,
                next_rewheeling_mileage=next_rewheeling_mileage
            )
            
            prediction = await PredictionService.create_wear_prediction(db, prediction_data)
            predictions.append(prediction)

        # 确定风险等级
        min_days = min(p.remaining_life_days for p in predictions)
        if min_days < 30:
            risk_level = "high"
        elif min_days < 90:
            risk_level = "medium"
        else:
            risk_level = "low"

        # 生成维护建议
        recommendations = []
        for i, pred in enumerate(predictions):
            if pred.remaining_life_days < 30:
                priority = "high"
                action = "演示阈值已接近，需复核实测数据"
                reason = f"预计{pred.remaining_life_days}天内达到演示阈值"
            elif pred.remaining_life_days < 90:
                priority = "medium"
                action = "复核演示情景与维护计划"
                reason = f"预计{pred.remaining_life_days}天内达到演示阈值"
            else:
                priority = "low"
                action = "记录演示结果"
                reason = "按演示参数计算，达到情景阈值的时间至少为90天"

            # 根据组件类型调整成本和停机时间
            base_cost = 2000
            base_downtime = 4
            if pred.component_type == "wheelset":
                cost_multiplier = 7.5  # 轮对镟修成本较高
                downtime_multiplier = 2.0  # 轮对镟修时间较长
            elif pred.component_type == "brake_pad":
                cost_multiplier = 1.5  # 制动片更换成本中等
                downtime_multiplier = 1.0
            else:  # pantograph
                cost_multiplier = 2.5  # 受电弓更换成本中等偏高
                downtime_multiplier = 1.5

            recommendations.append({
                "priority": priority,
                "component": f"{pred.component_type}-{pred.component_position}",
                "action": action,
                "reason": reason,
                "estimated_cost": int(base_cost * cost_multiplier),
                "estimated_downtime_hours": int(base_downtime * downtime_multiplier)
            })

        # 计算整体置信度
        overall_confidence = None

        # 创建预测结果记录
        result_data = PredictionResultCreate(
            vehicle_id=uuid_vehicle_id,
            risk_level=risk_level,
            overall_confidence=overall_confidence,
            total_predictions=len(predictions),
            maintenance_priority=risk_level,
            next_maintenance_date=min(p.replacement_date for p in predictions)
        )
        
        await PredictionService.create_prediction_result(db, result_data)

        return predictions, risk_level, overall_confidence, recommendations