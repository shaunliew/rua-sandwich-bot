if(NOT EXISTS "${CMAKE_CURRENT_LIST_DIR}/pager_config.h")
    message(FATAL_ERROR "copy main/pager_config.example.h to main/pager_config.h and fill it in")
endif()

idf_component_register(
    SRCS "main.c" "pager_logic.c" "pager_net.c" "pager_buzz.c" "pager_ui.c" "pager_sprites.c"
    INCLUDE_DIRS "."
    REQUIRES bsp esp_event esp_http_client esp_netif esp_timer esp_wifi nvs_flash
)
