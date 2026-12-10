/*******************************************************************************
 * @author  Jiahao ZHANG
 * @email   jiahao.zhang96@gmail.com
 * @date    09/11/2022
 * @version 2.0
 *
 * TAM (Trusted Autonomous Mobility)
 * Copyright (c) 2013, 2021 Institut de Recherche Technologique SystemX
 * All rights reserved.
 *******************************************************************************/

#include <boost/units/cmath.hpp>
#include <boost/units/systems/si/prefixes.hpp>
#include <vanetza/btp/ports.hpp>
#include "MDCpmAttack.h"


// const std::__cxx11::string objID = "Obj";
// const std::__cxx11::string ghostID = "ghost";
// int flag_creat_ghost = 0;

MDCpmAttack::MDCpmAttack() {
}


/**
   *  @brief initialize the attack that will further be added to the CPM (Calculate constant offset, positions and vairious constant attacks parameters)
   *  @param F2MD_CAMParameters* CAM Parameters
*/
void MDCpmAttack::init(F2MD_CPParameters *params, const traci::VehicleController* VehController) {
    
    this->mVehicleController = VehController;
    
    this->params = params;
    this->MaxRadarRange = params->MaxRadarRange;
    this->MaxMapBoundary = params->MaxMapBoundary;

    ConstDistX = genLib.RandomDouble(0, MaxRadarRange) * 100;
    ConstDistY = genLib.RandomDouble(0, MaxRadarRange) * 100;

    // ConstSpeedX = genLib.RandomDouble(0, params->RandomSpeed) * 100;
    // ConstSpeedY = genLib.RandomDouble(0, params->RandomSpeed) * 100;
    ConstSpeed = genLib.RandomDouble(0, params->RandomSpeed) * 100;


    ConstDistOffsetX = genLib.RandomDouble((1-params->cpParVar) * params->RandomDistOffsetX * 100,
            (1+params->cpParVar) * params->RandomDistOffsetX) * 100;
    ConstDistOffsetY = genLib.RandomDouble((1-params->cpParVar) * params->RandomDistOffsetY * 100,
            (1+params->cpParVar) * params->RandomDistOffsetY) * 100;

    // ConstSpeedOffsetX = genLib.RandomDouble((1-params->cpParVar) * params->RandomSpeedOffset,
    //         (1+params->cpParVar) * params->RandomSpeedOffset) * 100;
    // ConstSpeedOffsetY = genLib.RandomDouble((1-params->cpParVar) * params->RandomSpeedOffset,
    //         (1+params->cpParVar) * params->RandomSpeedOffset) * 100;
    ConstSpeedOffset = genLib.RandomDouble((1-params->cpParVar) * params->RandomSpeedOffset,
            (1+params->cpParVar) * params->RandomSpeedOffset) * 100;

    maxTimeOfMeasurement = 1500;     //ASN regulation


}

/**
 * @brief change the transmission frequency, preserve for the DoS attack
 * @param setBeaconInterval 
 */
void MDCpmAttack::setBeaconInterval(simtime_t* beaconInterval) {
    this->beaconInterval = beaconInterval;
}

/**
   *  @brief  launch the attack specified in the parameters. The attack is directly added to the CPM given as an input
   *  @param  AttackTypes AttackType.
   *  @param  CpmPayload_t* CPM on which the attack must be done.
*/
void MDCpmAttack::launchAttack(cpAttackTypes::Attacks myAttackType, PerceivedObjectContainer_t* poc) {
    if(poc == nullptr) return;
                        if(poc->list.count > 0){
                        switch (myAttackType) {
                        
                        // Constant XY distance modification for the perceived objects
                        // ENU reference system employed (Ego_coordinates(0,0))
                        case cpAttackTypes::MultiConstDist: {
                            //EV_INFO << "Launched Attack : ConstDist" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];
                                po->xDistance.value = ConstDistX;
                                po->yDistance.value = ConstDistY;
                            }
                        } break;

                        // Constant Velocity modification for all the perceived objects
                        // We only consider the attack in polarVelocity format according to the ASN1
                        case cpAttackTypes::MultiConstSpeed: {
                            //EV_INFO << "Launched Attack : ConstSpeed" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];
                                po->xSpeed.value = ConstSpeed;
                            }
                        } break;
                        
                        // Random XY distance modification for all perceived objects
                        // ENU reference system employed (Ego_coordinates(0,0))
                        case cpAttackTypes::MultiRandomDist: {
                            //EV_INFO << "Launched Attack : randomDist" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];
                                po->xDistance.value = genLib.RandomDouble(-MaxRadarRange * 100, MaxRadarRange * 100);
                                po->yDistance.value = genLib.RandomDouble(-MaxRadarRange * 100, MaxRadarRange * 100);
                            }
                        } break;

                        // Random Velocity modification for all perceived objects
                        // We only consider the attack in polarVelocity format according to the ASN1
                        case cpAttackTypes::MultiRandomSpeed: {
                            //EV_INFO << "Launched Attack : RandomSpeed" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];
                                po->xSpeed.value = genLib.RandomDouble(0, params->RandomSpeed * 100);
                            }
                        } break;
                        

                        // Random XY distance modification for a perceived object chosen randomly
                        // Attack on a random perceived object (different ID) for each CPM
                        // The random distance interval is [ -MaxMapBoundary, +MaxMapBoundary], 
                        // Unit: 0.01 m in ASN1 (*100 because we need to change the unit to 1 m)
                        case cpAttackTypes::SingleRandomDist: {
                            // std::cout << "*****Launched Attack : SingleRandomDist" << std::endl;
                            if (params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        int RandomDistMax = MaxMapBoundary * 100;
                                        auto xCoordinateValue = genLib.RandomInt(-RandomDistMax, RandomDistMax);
                                        auto yCoordinateValue = genLib.RandomInt(-RandomDistMax, RandomDistMax);
                                        if(xCoordinateValue > -131072 && xCoordinateValue < 131072){
                                            po->xDistance.value = xCoordinateValue;
                                        }else if(xCoordinateValue <= -131072){
                                            po->xDistance.value = -131072;
                                        }else if(xCoordinateValue >= 131071){
                                            po->xDistance.value = 131072; 
                                        }

                                        if(yCoordinateValue > -131072 && yCoordinateValue < 131072){
                                            po->yDistance.value = yCoordinateValue;
                                        }else if(yCoordinateValue <= -131072){
                                            po->yDistance.value = -131072;
                                        }else if(yCoordinateValue >= 131071){
                                            po->yDistance.value = 131072;
                                        }

                                        flagSD = true;
                                        break; 
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        if(poc->list.array[i]->objectID == SelectedStationID){
                                            PerceivedObject_t *po = poc->list.array[i];
                                            int RandomDistMax = MaxMapBoundary * 100;
                                            auto xCoordinateValue = genLib.RandomInt(-RandomDistMax, RandomDistMax);
                                            auto yCoordinateValue = genLib.RandomInt(-RandomDistMax, RandomDistMax);
                                            if(xCoordinateValue > -131072 && xCoordinateValue < 131072){
                                                po->xDistance.value = xCoordinateValue;
                                            }else if(xCoordinateValue <= -131072){
                                                po->xDistance.value = -131072;
                                            }else if(xCoordinateValue >= 131071){
                                                po->xDistance.value = 131072; 
                                            }

                                            if(yCoordinateValue > -131072 && yCoordinateValue < 131072){
                                                po->yDistance.value = yCoordinateValue;
                                            }else if(yCoordinateValue <= -131072){
                                                po->yDistance.value = -131072;
                                            }else if(yCoordinateValue >= 131071){
                                                po->yDistance.value = 131072;
                                            }
                                            break; 
                                        }
                                    }
                                }
                            }else{
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];
                                int RandomDistMax = MaxMapBoundary * 100;
                                auto xCoordinateValue = genLib.RandomInt(-RandomDistMax, RandomDistMax);
                                auto yCoordinateValue = genLib.RandomInt(-RandomDistMax, RandomDistMax);
                                if(xCoordinateValue > -131072 && xCoordinateValue < 131072){
                                    po->xDistance.value = xCoordinateValue;
                                }else if(xCoordinateValue <= -131072){
                                    po->xDistance.value = -131072;
                                }else if(xCoordinateValue >= 131071){
                                    po->xDistance.value = 131072;
                                }

                                if(yCoordinateValue > -131072 && yCoordinateValue < 131072){
                                    po->yDistance.value = yCoordinateValue;
                                }else if(yCoordinateValue <= -131072){
                                    po->yDistance.value = -131072;
                                }else if(yCoordinateValue >= 131071){
                                    po->yDistance.value = 131072;
                                } 
                            }
                             

                        } break;
                        
                        // Random Velocity modification for a perceived object chosen randomly
                        // Attack on a random perceived object (different ID) for each CPM
                        // The random speed interval is [ -100km/h, 100km/h ] ~= [ -28m/s, +28m/s] by default
                        // Unit: 0.01 m/s in ASN1 (*100 because we need to change the unit to 1 m/s)
                        case cpAttackTypes::SingleRandomSpeed: {
                            //EV_INFO << "Launched Attack : SingleRandomSpeed" << endl;
                            // std::cout << "******Launched Attack : SingleRandomSpeed" << endl;
                            if (params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        int RandomSpeedMax = params->RandomSpeed * 100;
                                        int genRandomSpeed = genLib.RandomInt(0, RandomSpeedMax);  // random speed magnitude [0, 28m/s]
                                        if (genRandomSpeed > 16381){
                                            po->xSpeed.value = 16383;
                                        }else if(genRandomSpeed > 0 && genRandomSpeed < 16382){
                                            po->xSpeed.value = genRandomSpeed;
                                        }else if(genRandomSpeed == 0){
                                            po->xSpeed.value = 0;
                                        }else{
                                            po->xSpeed.value = 16383;
                                        }
                                        flagSD = true;
                                        break;
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        int RandomSpeedMax = params->RandomSpeed * 100;
                                        int genRandomSpeed = genLib.RandomInt(0, RandomSpeedMax);  // random speed magnitude [0, 28m/s]
                                        if (genRandomSpeed > 16381){
                                            po->xSpeed.value = 16383;
                                        }else if(genRandomSpeed > 0 && genRandomSpeed < 16382){
                                            po->xSpeed.value = genRandomSpeed;
                                        }else if(genRandomSpeed == 0){
                                            po->xSpeed.value = 0;
                                        }else{
                                            po->xSpeed.value = 16383;
                                        }
                                    }
                                    break;
                                  }
                                }
                            }else{
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];
                                int RandomSpeedMax = params->RandomSpeed * 100;
                                int genRandomSpeed = genLib.RandomInt(0, RandomSpeedMax);  // random speed magnitude [0, 28m/s]
                                if (genRandomSpeed > 16381){
                                    po->xSpeed.value = 16383;
                                }else if(genRandomSpeed > 0 && genRandomSpeed < 16382){
                                    po->xSpeed.value = genRandomSpeed;
                                }else if(genRandomSpeed == 0){
                                    po->xSpeed.value = 0;
                                }else{
                                    po->xSpeed.value = 16383;
                                }
                            }
                            
                            

                            // auto& vehicle_api = mVehicleController->getTraCI()->vehicle;

                            // if (flag_creat_ghost > 0){
                            //     for(const auto& id:vehicle_api.getIDList()){
                            //         if (id == ghostID){
                            //             vehicle_api.setColor(ghostID,libsumo::TraCIColor(255,204,0,255));
                            //             vehicle_api.setSpeed(ghostID,double(genRandomSpeed/100));
                            //         }
                            //     }
                            // }else{
                                
                            //     auto RouteID = vehicle_api.getRouteID(objID);
                            //     auto vType = vehicle_api.getTypeID(objID);
                            //     string depart = "-1";
                            //     auto departlane = to_string(vehicle_api.getLaneIndex(objID));
                            //     auto LanePosition = to_string(vehicle_api.getLanePosition(objID));
                            //     vehicle_api.add(ghostID,RouteID,vType,depart,departlane,LanePosition);
                            // }

                            // flag_creat_ghost++;
                        } break;

                        // Const XY distance modification for a random perceived object
                        case cpAttackTypes::SingleConstDist: {
                            // std::cout << "Launched Attack : SingleConstDist" << std::endl;
                            if (params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        po->xDistance.value = ConstDistX;
                                        po->yDistance.value = ConstDistY;
                                        flagSD = true;
                                        break;
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        if(poc->list.array[i]->objectID == SelectedStationID){
                                            PerceivedObject_t *po = poc->list.array[i];
                                            po->xDistance.value = ConstDistX;
                                            po->yDistance.value = ConstDistY;
                                            break;
                                        }
                                    }
                                }
                            }else{
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];
                                po->xDistance.value = ConstDistX;
                                po->yDistance.value = ConstDistY;
                            }

                        } break;
                        
                        // Const Velocity modification for a random perceived object
                        // We only consider the attack in polarVelocity format according to the ASN1
                        case cpAttackTypes::SingleConstSpeed: {
                            // EV_INFO << "Launched Attack : SingleRandomSpeed" << endl;
                            if(params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        if (ConstSpeed > 16381){
                                            po->xSpeed.value = 16383;
                                        }else if(ConstSpeed > 0 && ConstSpeed < 16382){
                                            po->xSpeed.value = ConstSpeed;
                                        }else if(ConstSpeed == 0){
                                            po->xSpeed.value = 0;
                                        }else{
                                            po->xSpeed.value = 16383;
                                        }
                                        flagSD = true;
                                        break;
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        if(poc->list.array[i]->objectID == SelectedStationID){
                                            PerceivedObject_t *po = poc->list.array[i];
                                            if (ConstSpeed > 16381){
                                                po->xSpeed.value = 16383;
                                            }else if(ConstSpeed > 0 && ConstSpeed < 16382){
                                                po->xSpeed.value = ConstSpeed;
                                            }else if(ConstSpeed == 0){
                                                po->xSpeed.value = 0;
                                            }else{
                                                po->xSpeed.value = 16383;
                                            }
                                            break;
                                        }
                                    }
                                }
                            }else{
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];
                                if (ConstSpeed > 16381){
                                    po->xSpeed.value = 16383;
                                }else if(ConstSpeed > 0 && ConstSpeed < 16382){
                                    po->xSpeed.value = ConstSpeed;
                                }else if(ConstSpeed == 0){
                                    po->xSpeed.value = 0;
                                }else{
                                    po->xSpeed.value = 16383;
                                }
                            }
                            
                        } break;


                        // Each attacker injects a constant distance offset for a random perceived object in each CPM
                        case cpAttackTypes::SingleConstDistOffset: {
                            //EV_INFO << "Launched Attack : ConstDistOffset" << endl;
                            if(params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        auto SumConstDistOffsetX = po->xDistance.value + ConstDistOffsetX;
                                        auto SumConstDistOffsetY = po->yDistance.value + ConstDistOffsetY;
                                        if(SumConstDistOffsetX > -131072 && SumConstDistOffsetX < 131072){
                                            po->xDistance.value = SumConstDistOffsetX;
                                        }else if(SumConstDistOffsetX <= -131072){
                                            po->xDistance.value = -131072;
                                        }else if(SumConstDistOffsetX >= 131071){
                                            po->xDistance.value = 131072;
                                        }

                                        if(SumConstDistOffsetY > -131072 && SumConstDistOffsetY < 131072){  
                                            po->yDistance.value = SumConstDistOffsetY;
                                        }else if(SumConstDistOffsetY <= -131072){
                                            po->yDistance.value = -131072;
                                        }else if(SumConstDistOffsetY >= 131071){
                                            po->yDistance.value = 131072;
                                        }
                                    }
                                    flagSD = true;
                                    break;
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        if(poc->list.array[i]->objectID == SelectedStationID){
                                            PerceivedObject_t *po = poc->list.array[i];
                                            auto SumConstDistOffsetX = po->xDistance.value + ConstDistOffsetX;
                                            auto SumConstDistOffsetY = po->yDistance.value + ConstDistOffsetY;
                                            if(SumConstDistOffsetX > -131072 && SumConstDistOffsetX < 131072){
                                                po->xDistance.value = SumConstDistOffsetX;
                                            }else if(SumConstDistOffsetX <= -131072){
                                                po->xDistance.value = -131072;
                                            }else if(SumConstDistOffsetX >= 131071){
                                                po->xDistance.value = 131072;
                                            }

                                            if(SumConstDistOffsetY > -131072 && SumConstDistOffsetY < 131072){  
                                                po->yDistance.value = SumConstDistOffsetY;
                                            }else if(SumConstDistOffsetY <= -131072){
                                                po->yDistance.value = -131072;
                                            }else if(SumConstDistOffsetY >= 131071){
                                                po->yDistance.value = 131072;
                                            }
                                            break;
                                        }                                        
                                    }
                                }
                            }else{                          
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];
                                auto SumConstDistOffsetX = po->xDistance.value + ConstDistOffsetX;
                                auto SumConstDistOffsetY = po->yDistance.value + ConstDistOffsetY;
                                if(SumConstDistOffsetX > -131072 && SumConstDistOffsetX < 131072){
                                    po->xDistance.value = SumConstDistOffsetX;
                                }else if(SumConstDistOffsetX <= -131072){
                                    po->xDistance.value = -131072;
                                }else if(SumConstDistOffsetX >= 131071){
                                    po->xDistance.value = 131072;
                                }

                                if(SumConstDistOffsetY > -131072 && SumConstDistOffsetY < 131072){  
                                    po->yDistance.value = SumConstDistOffsetY;
                                }else if(SumConstDistOffsetY <= -131072){
                                    po->yDistance.value = -131072;
                                }else if(SumConstDistOffsetY >= 131071){
                                    po->yDistance.value = 131072;
                                }
                            }
                        } break;

                        // Each attacker injects a constant speed offset for a random perceived object in each CPM
                        // We only consider the attack in polarVelocity format according to the ASN1
                        case cpAttackTypes::SingleConstSpeedOffset: {
                            //EV_INFO << "Launched Attack : ConstSpeedOffset" << endl;
                            int index = genLib.RandomInt(0, poc->list.count-1);
                            PerceivedObject_t *po = poc->list.array[index];
                            auto SumConstSpeedOffset = po->xSpeed.value + ConstSpeedOffset; // ConstSpeedOffsetX need to correct 
                            if (SumConstSpeedOffset > 16381){
                                po->xSpeed.value = 16383;
                            }else if(SumConstSpeedOffset > 0 && SumConstSpeedOffset < 16382){
                                po->xSpeed.value = SumConstSpeedOffset;
                            }else if(SumConstSpeedOffset == 0){
                                po->xSpeed.value = 0;
                            }else{
                                po->xSpeed.value = 16383;
                            }
                        } break;


                        // Random distance offset modification for a random perceived object
                        // add noise to the distance, the noise adapts the Gaussian iid with mean = 0 and sigma = maxRadarRange / 10 
                        case cpAttackTypes::SingleRandomDistOffset: {
                            //EV_INFO << "Launched Attack : RandomDistOffset" << endl;
                            if(params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        double  RandDistOffsetX = genLib.GaussianRandomDouble(0, MaxRadarRange/10) * 100;
                                        double  RandDistOffsetY = genLib.GaussianRandomDouble(0, MaxRadarRange/10) * 100;

                                        auto SumRandDistOffsetX = po->xDistance.value + int(RandDistOffsetX);
                                        auto SumRandDistOffsetY = po->yDistance.value + int(RandDistOffsetY);
                                        if(SumRandDistOffsetX > -131072 && SumRandDistOffsetX < 131072){
                                            po->xDistance.value = SumRandDistOffsetX;
                                        }else if(SumRandDistOffsetX <= -131072){
                                            po->xDistance.value = -131072;
                                        }else if(SumRandDistOffsetX >= 131071){
                                            po->xDistance.value = 131072; 
                                        }

                                        if(SumRandDistOffsetY > -131072 && SumRandDistOffsetY < 131072){  
                                            po->yDistance.value = SumRandDistOffsetY;
                                        }else if(SumRandDistOffsetY <= -131072){
                                            po->yDistance.value = -131072;
                                        }else if(SumRandDistOffsetY >= 131071){
                                            po->yDistance.value = 131072;
                                        }

                                        flagSD = true;
                                        break;
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        if(poc->list.array[i]->objectID == SelectedStationID){
                                            PerceivedObject_t *po = poc->list.array[i];
                                            double  RandDistOffsetX = genLib.GaussianRandomDouble(0, MaxRadarRange/10) * 100;
                                            double  RandDistOffsetY = genLib.GaussianRandomDouble(0, MaxRadarRange/10) * 100;

                                            auto SumRandDistOffsetX = po->xDistance.value + int(RandDistOffsetX);
                                            auto SumRandDistOffsetY = po->yDistance.value + int(RandDistOffsetY);
                                            if(SumRandDistOffsetX > -131072 && SumRandDistOffsetX < 131072){
                                                po->xDistance.value = SumRandDistOffsetX;
                                            }else if(SumRandDistOffsetX <= -131072){
                                                po->xDistance.value = -131072;
                                            }else if(SumRandDistOffsetX >= 131071){
                                                po->xDistance.value = 131072; 
                                            }

                                            if(SumRandDistOffsetY > -131072 && SumRandDistOffsetY < 131072){  
                                                po->yDistance.value = SumRandDistOffsetY;
                                            }else if(SumRandDistOffsetY <= -131072){
                                                po->yDistance.value = -131072;
                                            }else if(SumRandDistOffsetY >= 131071){
                                                po->yDistance.value = 131072;
                                            }
                                            break;
                                        }
                                    }    
                                }
                            }else{
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];

                                double  RandDistOffsetX = genLib.GaussianRandomDouble(0, MaxRadarRange/10) * 100;
                                double  RandDistOffsetY = genLib.GaussianRandomDouble(0, MaxRadarRange/10) * 100;

                                auto SumRandDistOffsetX = po->xDistance.value + int(RandDistOffsetX);
                                auto SumRandDistOffsetY = po->yDistance.value + int(RandDistOffsetY);
                                if(SumRandDistOffsetX > -131072 && SumRandDistOffsetX < 131072){
                                    po->xDistance.value = SumRandDistOffsetX;
                                }else if(SumRandDistOffsetX <= -131072){
                                    po->xDistance.value = -131072;
                                }else if(SumRandDistOffsetX >= 131071){
                                    po->xDistance.value = 131072;
                                }

                                if(SumRandDistOffsetY > -131072 && SumRandDistOffsetY < 131072){  
                                    po->yDistance.value = SumRandDistOffsetY;
                                }else if(SumRandDistOffsetY <= -131072){
                                    po->yDistance.value = -131072;
                                }else if(SumRandDistOffsetY >= 131071){
                                    po->yDistance.value = 131072;
                                }
                            }
                        } break;
                        

                        //  Random speed offset modification for a random perceived object
                        //  add noise to the velocity, the noise adapts the Gaussian iid with mean = 0 and sigma = real_velocity / 10
                        // We only consider the attack in polarVelocity format according to the ASN1
                        case cpAttackTypes::SingleRandomSpeedOffset: {
                            if(params->KeepSameID){
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    if(poc->list.array[i]->objectID == SelectedStationID){
                                        PerceivedObject_t *po = poc->list.array[i];
                                        double curSpeed = po->xSpeed.value / 100;
                                        double RandSpeedOffset = fabs(genLib.GaussianRandomDouble(0, curSpeed) * 100);
                                        auto SumRandSpeedOffset = po->xSpeed.value + int(RandSpeedOffset);
                                        if (SumRandSpeedOffset > 16381){
                                            po->xSpeed.value = 16383;
                                        }else if(SumRandSpeedOffset > 0 && SumRandSpeedOffset < 16382){
                                            po->xSpeed.value = SumRandSpeedOffset;
                                        }else if(SumRandSpeedOffset == 0){
                                            po->xSpeed.value = 0;
                                        }else{
                                            po->xSpeed.value = 16383;
                                        }
                                        flagSD = true;
                                        break;
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        if(poc->list.array[i]->objectID == SelectedStationID){
                                            PerceivedObject_t *po = poc->list.array[i];
                                            double curSpeed = po->xSpeed.value / 100;
                                            double RandSpeedOffset = fabs(genLib.GaussianRandomDouble(0, curSpeed) * 100);
                                            auto SumRandSpeedOffset = po->xSpeed.value + int(RandSpeedOffset);
                                            if (SumRandSpeedOffset > 16381){
                                                po->xSpeed.value = 16383;
                                            }else if(SumRandSpeedOffset > 0 && SumRandSpeedOffset < 16382){
                                                po->xSpeed.value = SumRandSpeedOffset;
                                            }else if(SumRandSpeedOffset == 0){
                                                po->xSpeed.value = 0;
                                            }else{
                                                po->xSpeed.value = 16383;
                                            }
                                            break;
                                        }
                                    } 
                                }

                            }else{
                                int index = genLib.RandomInt(0, poc->list.count-1);
                                PerceivedObject_t *po = poc->list.array[index];
                                double curSpeed = po->xSpeed.value / 100;

                                double RandSpeedOffset = fabs(genLib.GaussianRandomDouble(0, curSpeed) * 100);
                                auto SumRandSpeedOffset = po->xSpeed.value + int(RandSpeedOffset);
                                if (SumRandSpeedOffset > 16381){
                                    po->xSpeed.value = 16383;
                                }else if(SumRandSpeedOffset > 0 && SumRandSpeedOffset < 16382){
                                    po->xSpeed.value = SumRandSpeedOffset;
                                }else if(SumRandSpeedOffset == 0){
                                    po->xSpeed.value = 0;
                                }else{
                                    po->xSpeed.value = 16383;
                                }
                            }
                        } break;

                        // Constant distance offset modification for all perceived objects
                        case cpAttackTypes::MultiConstDistOffset: {
                            //EV_INFO << "Launched Attack : MultiConstDistOffset" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];
                                po->xDistance.value = po->xDistance.value + ConstDistOffsetX;
                                po->yDistance.value = po->yDistance.value + ConstDistOffsetY;
                            }
                        } break;


                        // Constant speed offset modification for all perceived objects
                        // We only consider the attack in polarVelocity format according to the ASN1
                        case cpAttackTypes::MultiConstSpeedOffset: {
                            //EV_INFO << "Launched Attack : MultiConstSpeedOffset" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];
                                po->xSpeed.value = po->xSpeed.value + ConstSpeedOffset; // ConstSpeedOffsetX need to correct
                            }
                        } break;


                        // Random distance offset modification for multiple perceived objects
                        case cpAttackTypes::MultiRandomDistOffset: {
                            //EV_INFO << "Launched Attack : MultiRandomDistOffset" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];

                                double RandDistOffsetX = genLib.RandomDouble((1-params->cpParVar) * params->RandomDistOffsetX * 100,
                                (1+params->cpParVar) * params->RandomDistOffsetX * 100);
                                double RandDistOffsetY = genLib.RandomDouble((1-params->cpParVar) * params->RandomDistOffsetY * 100,
                                (1+params->cpParVar) * params->RandomDistOffsetY * 100);

                                po->xDistance.value = po->xDistance.value + RandDistOffsetX;
                                po->yDistance.value = po->yDistance.value + RandDistOffsetY;
                            }
                        } break;



                        // Random speed offset modification for all perceived objects
                        case cpAttackTypes::MultiRandomSpeedOffset: {
                            //EV_INFO << "Launched Attack : MultiRandomSpeedOffset" << endl;
                            for (int i =0; i < poc->list.count; i++) {
                                PerceivedObject_t *po = poc->list.array[i];

                                double randSpeedOffset = genLib.RandomDouble((1-params->cpParVar) * params->RandomSpeedOffset * 100,
                                (1+params->cpParVar) * params->RandomSpeedOffset * 100);
                                
                                po->xSpeed.value = po->xSpeed.value + randSpeedOffset;
                            }
                        } break;


                        // Drop single object: Drop an object randomly chosen from the Perceived Dynamic Object list
                        // KeepSameID:: dropping the same object as long as it stays in the list  
                        case cpAttackTypes::DropObj: {
                            //EV_INFO << "Launched Attack : DropObj" << endl;
                            if(params->KeepSameID){
                                // std::cout << "####Launched Attack : DropObj_KeepSameID" << endl;
                                bool flagSD = false;
                                for(int i=0;i < poc->list.count; i++){
                                    const int ObjStationID = poc->list.array[i]->objectID;
                                    if(ObjStationID == SelectedStationID){
                                        if(poc->list.count > 1){
                                            asn_sequence_del(&poc->list, i, 0);
                                        }else{
                                            asn_sequence_empty(&poc->list);
                                        }
                                        flagSD = true;
                                        break;
                                    }
                                }
                                if(!flagSD){
                                    InitSelectedStationID(poc);
                                    for(int i=0;i < poc->list.count; i++){
                                        const int ObjStationID = poc->list.array[i]->objectID;
                                        if(ObjStationID == SelectedStationID){
                                            if(poc->list.count > 1){
                                                asn_sequence_del(&poc->list, i, 0);
                                            }else{
                                                asn_sequence_empty(&poc->list);
                                            }
                                            break;
                                        }
                                    }
                                }
                            }else{
                                // std::cout << "####Launched Attack : DropObj" << endl;
                                if(poc->list.count > 1){
                                    int DropObj_index = genLib.RandomInt(0, poc->list.count-1);
                                    asn_sequence_del(&poc->list,DropObj_index,0);
                                }else if(poc->list.count == 1){       
                                    // if the list existe only one perceiived object, the attacker should delete the whole perception data container
                                    // to adapt the CPM standard
                                    asn_sequence_empty(&poc->list);
                                }
                            }
                        } break;

                        // Drop all perceived objects
                        case cpAttackTypes::DropAllObj: {
                            //EV_INFO << "####Launched Attack : DropAllObj" << endl;
                            // std::cout << "####Launched Attack : DropAllObj" << endl;

                            asn_sequence_empty(&poc->list);
                        } break;


                        // Add a dynamic ghost with a fixed ID and offset XY
                        // Inject a reasonable ghost vehicle
                        case cpAttackTypes::AddObj: {
                            // std::cout << "####Launched Attack : addObj" << endl;
                            auto object = vanetza::asn1::allocate<PerceivedObject_t>();
                            object->objectID = 99;
                            object->timeOfMeasurement = TimeOfMeasurement_oneMilliSecond;
                            object->xDistance.value = DistanceValue_oneMeter * 50;
                            object->xDistance.confidence = DistanceConfidence_unavailable;
                            object->yDistance.value = DistanceValue_oneMeter;
                            object->yDistance.confidence = DistanceConfidence_unavailable;
                            object->xSpeed.value = 0;
                            object->xSpeed.confidence = SpeedConfidence_unavailable;
                            object->ySpeed.value = 0;
                            object->ySpeed.confidence = SpeedConfidence_unavailable;
                            ASN_SEQUENCE_ADD(poc, object);
                        } break;
                    }
                }else{
                    switch (myAttackType) {
                        case cpAttackTypes::AddObj: {
                            auto object = vanetza::asn1::allocate<PerceivedObject_t>();
                            object->objectID = 99;
                            object->timeOfMeasurement = TimeOfMeasurement_oneMilliSecond;
                            object->xDistance.value = DistanceValue_oneMeter * 50;
                            object->xDistance.confidence = DistanceConfidence_unavailable;
                            object->yDistance.value = DistanceValue_oneMeter;
                            object->yDistance.confidence = DistanceConfidence_unavailable;
                            object->xSpeed.value = 0;
                            object->xSpeed.confidence = SpeedConfidence_unavailable;
                            object->ySpeed.value = 0;
                            object->ySpeed.confidence = SpeedConfidence_unavailable;
                            ASN_SEQUENCE_ADD(poc, object);
                        }break;

    }
}


/**
 * @brief initialize the attacked target ID 
 * @param poc PerceivedObjectContainer
 */
    }
void MDCpmAttack::InitSelectedStationID(PerceivedObjectContainer *poc){
    const int RandomIndx = genLib.RandomInt(0, poc->list.count-1);
    cout << "RandomIndx:::" << RandomIndx << endl;
    SelectedStationID = poc->list.array[RandomIndx]->objectID;
    cout << "SelectedStationID:::" << SelectedStationID << endl;
}